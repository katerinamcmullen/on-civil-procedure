"""Read current Ontario e-Laws document snapshots."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any

from ._source_fetch import SourceSnapshot

ELAWS_CURRENCY_URL = (
    "https://www.ontario.ca/laws/api/v2/legislation/en/currency-date"
)
_DOCUMENT_URL_ROOT = (
    "https://www.ontario.ca/laws/api/v2/legislation/en/doc-search"
)
_ALIAS = re.compile(r"^(?:regulation|statute)/[a-z0-9]+$")
_DOCUMENT_SOURCE = re.compile(
    r"^(?:elaws/[a-z0-9]+_e\.html|"
    r"html/(?:regs|statutes)/english/elaws_(?:regs|statutes)_"
    r"[a-z0-9]+_e\.htm)$"
)
_CURRENCY_DATE = re.compile(r"[A-Z][a-z]+ [1-9][0-9]?, [0-9]{4}\n")
_LAST_AMENDMENT = re.compile(r"^Last amendment:\s*(.+?)\.$")
_REGULATION_AMENDMENT = re.compile(
    r"^(?:O\. Reg\. )?(?P<number>[0-9]+/[0-9]+)$"
)
_STATUTE_AMENDMENT = re.compile(r"^[0-9]{4}, c\.\s*[0-9]+(?:, .+)?$")
_UTC_TIMESTAMP = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"\.[0-9]+Z$"
)


class ElawsSourceError(ValueError):
    """An e-Laws snapshot did not match its expected official identity."""


@dataclass(frozen=True, slots=True)
class ElawsDocumentIdentity:
    alias: str
    title: str
    citation: str
    document_source: str
    wire_volume: str | int

    def __post_init__(self) -> None:
        if (
            _ALIAS.fullmatch(self.alias) is None
            or not self.title
            or not self.citation
            or _DOCUMENT_SOURCE.fullmatch(self.document_source) is None
            or isinstance(self.wire_volume, bool)
            or not isinstance(self.wire_volume, (str, int))
            or (isinstance(self.wire_volume, str) and not self.wire_volume)
            or (isinstance(self.wire_volume, int) and self.wire_volume < 0)
        ):
            raise ValueError("e-Laws document identity is invalid")

    @property
    def source_url(self) -> str:
        return f"{_DOCUMENT_URL_ROOT}/{self.alias}"


ELAWS_RULES_IDENTITY = ElawsDocumentIdentity(
    alias="regulation/900194",
    title="RULES OF CIVIL PROCEDURE",
    citation="R.R.O. 1990, Reg. 194",
    document_source="elaws/900194_e.html",
    wire_volume="R.R.O. 1990, Reg. 194",
)
ELAWS_RULES_URL = ELAWS_RULES_IDENTITY.source_url
ELAWS_FAMILY_RULES_IDENTITY = ElawsDocumentIdentity(
    alias="regulation/990114",
    title="FAMILY LAW RULES",
    citation="O. Reg. 114/99",
    document_source="elaws/990114_e.html",
    wire_volume="O. Reg. 114/99",
)
ELAWS_FAMILY_RULES_URL = ELAWS_FAMILY_RULES_IDENTITY.source_url
ELAWS_FEES_IDENTITY = ElawsDocumentIdentity(
    alias="regulation/920293",
    title="SUPERIOR COURT OF JUSTICE AND COURT OF APPEAL -  FEES",
    citation="O. Reg. 293/92",
    document_source="elaws/920293_e.html",
    wire_volume="O. Reg. 293/92",
)
ELAWS_FEES_URL = ELAWS_FEES_IDENTITY.source_url


@dataclass(frozen=True, slots=True)
class ElawsDocument:
    alias: str
    title: str
    citation: str
    document_source: str
    consolidation_from: date
    currency_date: date
    last_amendment: str
    content: str


def read_elaws_document(
    document_snapshot: SourceSnapshot,
    currency_snapshot: SourceSnapshot,
    *,
    expected: ElawsDocumentIdentity,
) -> ElawsDocument:
    """Return one validated current document or refuse the source snapshots."""

    _require_snapshot(
        document_snapshot,
        expected_url=expected.source_url,
    )
    _require_snapshot(
        currency_snapshot,
        expected_url=ELAWS_CURRENCY_URL,
    )
    envelope = _object(document_snapshot.text)
    _require_equal(envelope, "alias", expected.alias)
    _require_equal(envelope, "state", "current")
    _require_equal(envelope, "title", expected.title)
    _require_equal(envelope, "volume", expected.wire_volume)
    _require_equal(envelope, "docSource", expected.document_source)

    consolidation_from = _utc_date(envelope.get("dateFrom"))
    comments = envelope.get("comments")
    if not isinstance(comments, dict):
        raise ElawsSourceError("e-Laws document comments are missing")
    expected_period = (
        f"{consolidation_from:%B} {consolidation_from.day}, "
        f"{consolidation_from.year}"
    )
    consolidation_period = comments.get("consolidationPeriod")
    if not isinstance(consolidation_period, str) or (
        _html_text(consolidation_period) != expected_period
    ):
        raise ElawsSourceError(
            "e-Laws document consolidationPeriod is unexpected"
        )
    last_amendment = _last_amendment(
        comments.get("comment"),
        regulation=expected.alias.startswith("regulation/"),
    )
    currency_date = _currency_date(currency_snapshot.text)
    if consolidation_from > currency_date:
        raise ElawsSourceError(
            "e-Laws consolidation start is later than its currency date"
        )
    content = envelope.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ElawsSourceError("e-Laws document content is missing")
    return ElawsDocument(
        alias=expected.alias,
        title=expected.title,
        citation=expected.citation,
        document_source=expected.document_source,
        consolidation_from=consolidation_from,
        currency_date=currency_date,
        last_amendment=last_amendment,
        content=content,
    )


def _require_snapshot(snapshot: SourceSnapshot, *, expected_url: str) -> None:
    if snapshot.requested_url != expected_url:
        raise ElawsSourceError("e-Laws snapshot requested URL is unexpected")
    if snapshot.content_type != "application/json":
        raise ElawsSourceError("e-Laws snapshot content type is unexpected")


def _object(value: str) -> dict[str, Any]:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ElawsSourceError(f"e-Laws document repeats field {key!r}")
            result[key] = item
        return result

    try:
        parsed: object = json.loads(value, object_pairs_hook=unique_object)
    except ElawsSourceError:
        raise
    except (TypeError, ValueError) as error:
        raise ElawsSourceError("e-Laws document envelope is invalid") from error
    if not isinstance(parsed, dict):
        raise ElawsSourceError("e-Laws document envelope is not an object")
    return parsed


def _require_equal(value: dict[str, Any], key: str, expected: object) -> None:
    if value.get(key) != expected:
        raise ElawsSourceError(f"e-Laws document {key} is unexpected")


def _utc_date(value: object) -> date:
    if not isinstance(value, str) or _UTC_TIMESTAMP.fullmatch(value) is None:
        raise ElawsSourceError("e-Laws document dateFrom is invalid")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").date()
    except ValueError as error:
        raise ElawsSourceError("e-Laws document dateFrom is invalid") from error


def _currency_date(value: str) -> date:
    if _CURRENCY_DATE.fullmatch(value) is None:
        raise ElawsSourceError("e-Laws currency response is invalid")
    try:
        return datetime.strptime(value.removesuffix("\n"), "%B %d, %Y").date()
    except ValueError as error:
        raise ElawsSourceError("e-Laws currency response is invalid") from error


def _last_amendment(value: object, *, regulation: bool) -> str:
    if not isinstance(value, str):
        raise ElawsSourceError("e-Laws last amendment is missing")
    text = _html_text(value)
    if text == "No amendments.":
        return "No amendments"
    match = _LAST_AMENDMENT.fullmatch(text)
    if match is None:
        raise ElawsSourceError("e-Laws last amendment is invalid")
    amendment = match.group(1)
    regulation_match = _REGULATION_AMENDMENT.fullmatch(amendment)
    if regulation and regulation_match is not None:
        return f"O. Reg. {regulation_match.group('number')}"
    if not regulation and _STATUTE_AMENDMENT.fullmatch(amendment) is not None:
        return amendment
    raise ElawsSourceError("e-Laws last amendment is invalid")


def _html_text(value: str) -> str:
    class TextParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.parts: list[str] = []

        def handle_data(self, data: str) -> None:
            self.parts.append(data)

    parser = TextParser()
    parser.feed(value)
    parser.close()
    return " ".join("".join(parser.parts).replace("\xa0", " ").split())
