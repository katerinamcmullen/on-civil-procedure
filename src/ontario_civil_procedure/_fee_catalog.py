"""Parse O. Reg. 293/92 into source-ordered fee records."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser

FEES_URL = "https://www.ontario.ca/laws/regulation/920293"

_BODY_CLASSES = {
    "section",
    "section-e",
    "subsection-e",
    "paragraph-e",
    "subpara-e",
    "subsubpara-e",
    "clause-e",
}
_SECTION = re.compile(r"^(\d+(?:\.\d+)*)\.?\s*(.*)$")
_SUBSECTION = re.compile(r"^\((\d+)\)\s*(.*)$")
_PARAGRAPH = re.compile(r"^(\d+)\.\s*(.*)$")
_SUBPARAGRAPH = re.compile(r"^([ivxlcdm]+)\.\s*(.*)$", re.I)
_ITEM = re.compile(r"^([A-Z])\.\s*(.*)$")
_CLAUSE = re.compile(r"^\(([a-z])\)\s*(.*)$")


class FeeCatalogError(ValueError):
    """The official fee regulation did not have the accepted structure."""


@dataclass(frozen=True, slots=True)
class _ParagraphNode:
    class_name: str
    text: str


class _ParagraphParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[_ParagraphNode] = []
        self._class_name: str | None = None
        self._text: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag.casefold() != "p":
            return
        self._finish()
        classes = (dict(attrs).get("class") or "").split()
        self._class_name = next(
            (class_name for class_name in classes if class_name in _BODY_CLASSES),
            classes[0] if classes else "",
        )

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "p":
            self._finish()

    def handle_data(self, data: str) -> None:
        if self._class_name is not None:
            self._text.append(data)

    def close(self) -> None:
        super().close()
        self._finish()

    def _finish(self) -> None:
        if self._class_name is None:
            return
        self.paragraphs.append(
            _ParagraphNode(self._class_name, _normalize("".join(self._text)))
        )
        self._class_name = None
        self._text = []


@dataclass(frozen=True, slots=True)
class FeeProvision:
    provision_id: str
    pinpoint: str
    text: str
    order: int


@dataclass(frozen=True, slots=True)
class FeeCatalog:
    consolidation_from: date
    currency_date: date
    last_amendment: str
    provisions: tuple[FeeProvision, ...]

    @property
    def content_digest(self) -> str:
        """Fingerprint parsed legal content independently of currency date."""

        return _json_sha256(self._content_payload())

    @property
    def digest(self) -> str:
        return _json_sha256(
            {
                **self._content_payload(),
                "currency_date": self.currency_date.isoformat(),
            }
        )

    def _content_payload(self) -> dict[str, object]:
        return {
            "consolidation_from": self.consolidation_from.isoformat(),
            "last_amendment": self.last_amendment,
            "provisions": [
                {
                    "provision_id": provision.provision_id,
                    "pinpoint": provision.pinpoint,
                    "text": provision.text,
                }
                for provision in self.provisions
            ],
        }


@dataclass(frozen=True, slots=True)
class _Candidate:
    section: str
    subsection: str | None
    paragraph: str | None
    subparagraph: str | None
    item: str | None
    clause: str | None
    kind: str
    source_text: str
    rendered_text: str
    order: int

    @property
    def key(self) -> tuple[str | None, ...]:
        return (
            self.section,
            self.subsection,
            self.paragraph,
            self.subparagraph,
            self.item,
            self.clause,
            self.kind,
        )


def parse_fee_catalog(
    fees_html: str,
    *,
    consolidation_from: date,
    currency_date: date,
    last_amendment: str,
) -> FeeCatalog:
    paragraphs = _paragraphs(fees_html)
    candidates = _body_candidates(paragraphs)
    provisions = _materialize(candidates)
    if len({item.provision_id for item in provisions}) != len(provisions):
        raise FeeCatalogError("fee catalog generated duplicate provision ids")
    return FeeCatalog(
        consolidation_from=consolidation_from,
        currency_date=currency_date,
        last_amendment=last_amendment,
        provisions=provisions,
    )


def fee_authority(
    catalog: FeeCatalog,
    *,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.oreg-293-92-superior-court-fees"
    provisions = [
        {
            "provision_id": provision.provision_id,
            "authority_id": authority_id,
            "pinpoint": provision.pinpoint,
            "text": provision.text,
            "text_sha256": hashlib.sha256(provision.text.encode()).hexdigest(),
            "official_locator": FEES_URL,
            "as_of_date": catalog.currency_date,
            "verified_on": reviewed_on,
            "verification_status": verification_status,
            "official_source": FEES_URL,
        }
        for provision in catalog.provisions
    ]
    return {
        "authority_id": authority_id,
        "provision_id_prefix": "provision.oreg-293-92",
        "authority_kind": "regulation",
        "title": "Superior Court of Justice and Court of Appeal — Fees",
        "citation": "O. Reg. 293/92",
        "official_url": FEES_URL,
        "consolidation_from": catalog.consolidation_from,
        "currency_date": catalog.currency_date,
        "last_amendment": catalog.last_amendment,
        "provisions": provisions,
        "as_of_date": catalog.currency_date,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": FEES_URL,
    }


def _paragraphs(document: str) -> tuple[_ParagraphNode, ...]:
    parser = _ParagraphParser()
    parser.feed(document)
    parser.close()
    return tuple(parser.paragraphs)


def _normalize(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _json_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _body_candidates(paragraphs: tuple[_ParagraphNode, ...]) -> tuple[_Candidate, ...]:
    candidates: list[_Candidate] = []
    found_sections: set[str] = set()
    section: str | None = None
    subsection: str | None = None
    paragraph_number: str | None = None
    subparagraph: str | None = None
    item: str | None = None
    clause: str | None = None
    section_text = ""
    subsection_text = ""
    paragraph_text = ""
    subparagraph_text = ""
    order = 0

    for node in paragraphs:
        if node.class_name not in _BODY_CLASSES or not node.text:
            continue
        kind = node.class_name.removesuffix("-e")
        own_text = node.text
        if kind == "section":
            matched = _SECTION.fullmatch(own_text)
            if matched is None:
                raise FeeCatalogError(f"invalid fee section: {own_text}")
            section, remainder = matched.groups()
            if section not in {"1", "1.1", "1.2", "2", "3", "4", "5", "6", "7"}:
                raise FeeCatalogError(f"unexpected fee regulation section: {section}")
            found_sections.add(section)
            subsection_match = _SUBSECTION.fullmatch(remainder)
            subsection = subsection_match.group(1) if subsection_match else None
            paragraph_number = subparagraph = item = clause = None
            section_text = own_text
            subsection_text = own_text
            paragraph_text = subparagraph_text = ""
        elif section is None:
            continue
        elif kind == "subsection":
            matched = _SUBSECTION.fullmatch(own_text)
            if matched is None:
                raise FeeCatalogError(f"invalid fee subsection: {own_text}")
            subsection = matched.group(1)
            paragraph_number = subparagraph = item = clause = None
            subsection_text = own_text
            paragraph_text = subparagraph_text = ""
        elif kind == "paragraph":
            matched = _PARAGRAPH.fullmatch(own_text)
            if matched is None:
                raise FeeCatalogError(f"invalid fee paragraph: {own_text}")
            paragraph_number = matched.group(1)
            subparagraph = item = clause = None
            paragraph_text = own_text
            subparagraph_text = ""
        elif kind == "subpara":
            matched = _SUBPARAGRAPH.fullmatch(own_text)
            if matched is None:
                raise FeeCatalogError(f"invalid fee subparagraph: {own_text}")
            subparagraph = matched.group(1).casefold()
            item = clause = None
            subparagraph_text = own_text
        elif kind == "subsubpara":
            matched = _ITEM.fullmatch(own_text)
            if matched is None:
                raise FeeCatalogError(f"invalid fee item: {own_text}")
            item = matched.group(1)
            clause = None
        elif kind == "clause":
            matched = _CLAUSE.fullmatch(own_text)
            if matched is None:
                raise FeeCatalogError(f"invalid fee clause: {own_text}")
            clause = matched.group(1)

        if section == "1.2" and kind != "section":
            continue
        if section == "1" and paragraph_number == "3" and subparagraph in {"vi", "vii"}:
            continue
        if "Revoked" in own_text:
            continue

        context = [section_text]
        if kind == "clause" and subsection_text != section_text:
            context.append(subsection_text)
        if kind in {"subpara", "subsubpara"} and paragraph_text:
            context.append(paragraph_text)
        if kind == "subsubpara" and subparagraph_text:
            context.append(subparagraph_text)
        if kind != "section":
            context.append(own_text)
        rendered = " ".join(dict.fromkeys(value for value in context if value))
        candidates.append(
            _Candidate(
                section=section,
                subsection=subsection,
                paragraph=paragraph_number,
                subparagraph=subparagraph,
                item=item,
                clause=clause,
                kind=kind,
                source_text=own_text,
                rendered_text=rendered,
                order=order,
            )
        )
        order += 1

    expected_sections = {"1", "1.1", "1.2", "2", "3", "4", "5", "6", "7"}
    if found_sections != expected_sections:
        raise FeeCatalogError(
            f"unexpected fee regulation sections: {sorted(found_sections)!r}"
        )
    return tuple(candidates)


def _materialize(candidates: tuple[_Candidate, ...]) -> tuple[FeeProvision, ...]:
    by_key = {candidate.key: candidate for candidate in candidates}
    construction_keys = {
        ("3", "1", None, None, None, None, "section"),
        ("3", "1", "1", None, None, None, "paragraph"),
        ("3", "1", "2", None, None, None, "paragraph"),
        ("3", "1", "2", "i", None, None, "subpara"),
    }
    adjustment_keys = {
        ("6", "1", None, None, None, None, "section"),
        ("6", "1", "1", None, None, None, "paragraph"),
        ("6", "1", "2", None, None, None, "paragraph"),
        ("6", "1", "3", None, None, None, "paragraph"),
    }
    adjustment_limit_keys = {
        ("6", "3", None, None, None, None, "subsection"),
        ("6", "3", None, None, None, "a", "clause"),
        ("6", "3", None, None, None, "b", "clause"),
    }
    for key in construction_keys | adjustment_keys | adjustment_limit_keys:
        if key not in by_key:
            raise FeeCatalogError(f"required fee regulation row was not found: {key}")

    excluded = construction_keys | adjustment_keys | adjustment_limit_keys
    provisions = [
        _to_provision(candidate)
        for candidate in candidates
        if candidate.key not in excluded and not _has_descendant(candidate, candidates)
    ]
    construction = tuple(
        by_key[key]
        for key in (
            ("3", "1", None, None, None, None, "section"),
            ("3", "1", "1", None, None, None, "paragraph"),
            ("3", "1", "2", None, None, None, "paragraph"),
            ("3", "1", "2", "i", None, None, "subpara"),
        )
    )
    adjustment = tuple(
        by_key[key]
        for key in (
            ("6", "1", None, None, None, None, "section"),
            ("6", "1", "1", None, None, None, "paragraph"),
            ("6", "1", "2", None, None, None, "paragraph"),
            ("6", "1", "3", None, None, None, "paragraph"),
        )
    )
    adjustment_limit = tuple(
        by_key[key]
        for key in (
            ("6", "3", None, None, None, None, "subsection"),
            ("6", "3", None, None, None, "a", "clause"),
            ("6", "3", None, None, None, "b", "clause"),
        )
    )
    provisions.extend(
        (
            FeeProvision(
                provision_id="provision.oreg-293-92-3-1-1-to-2-i",
                pinpoint="section 3 (1), paragraphs 1 and 2 i",
                text=" ".join(item.source_text for item in construction),
                order=construction[0].order,
            ),
            FeeProvision(
                provision_id="provision.oreg-293-92-6-1",
                pinpoint="section 6 (1)",
                text=" ".join(item.source_text for item in adjustment),
                order=adjustment[0].order,
            ),
            FeeProvision(
                provision_id=(
                    "provision.oreg-293-92-section-6-3-full-cost-recovery-limit"
                ),
                pinpoint="section 6 (3)",
                text=" ".join(item.source_text for item in adjustment_limit),
                order=adjustment_limit[0].order,
            ),
        )
    )
    return tuple(sorted(provisions, key=lambda item: item.order))


def _has_descendant(
    candidate: _Candidate,
    candidates: tuple[_Candidate, ...],
) -> bool:
    if candidate.kind == "section":
        return any(
            other.section == candidate.section
            and other.subsection == candidate.subsection
            and other.paragraph is not None
            for other in candidates
        )
    if candidate.kind == "subsection":
        return any(
            other.section == candidate.section
            and other.subsection == candidate.subsection
            and (other.paragraph is not None or other.clause is not None)
            for other in candidates
        )
    if candidate.kind == "paragraph":
        return any(
            other.section == candidate.section
            and other.subsection == candidate.subsection
            and other.paragraph == candidate.paragraph
            and other.subparagraph is not None
            for other in candidates
        )
    if candidate.kind == "subpara":
        return any(
            other.section == candidate.section
            and other.subsection == candidate.subsection
            and other.paragraph == candidate.paragraph
            and other.subparagraph == candidate.subparagraph
            and other.item is not None
            for other in candidates
        )
    return False


def _to_provision(candidate: _Candidate) -> FeeProvision:
    pinpoint = _pinpoint(candidate)
    if candidate.key == ("1", "1", "1", "i", None, None, "subpara"):
        provision_id = "provision.oreg-293-92-1-1-1-i"
        pinpoint = "section 1 (1), paragraph 1, subparagraph i"
    elif candidate.key == ("1.2", "1", None, None, None, None, "section"):
        provision_id = "provision.oreg-293-92-1-2-1-opening"
        pinpoint = "section 1.2 (1), opening words"
    else:
        suffix = re.sub(r"[^a-z0-9]+", "-", pinpoint.casefold()).strip("-")
        provision_id = f"provision.oreg-293-92-{suffix}"
    return FeeProvision(
        provision_id=provision_id,
        pinpoint=pinpoint,
        text=candidate.rendered_text,
        order=candidate.order,
    )


def _pinpoint(candidate: _Candidate) -> str:
    value = f"section {candidate.section}"
    if candidate.subsection is not None:
        value += f" ({candidate.subsection})"
    if candidate.paragraph is not None:
        value += f", paragraph {candidate.paragraph}"
    if candidate.subparagraph is not None:
        value += f", subparagraph {candidate.subparagraph}"
    if candidate.item is not None:
        value += f", item {candidate.item}"
    if candidate.clause is not None:
        value += f", clause ({candidate.clause})"
    if candidate.kind in {"section", "subsection"}:
        value += ", opening words"
    return value
