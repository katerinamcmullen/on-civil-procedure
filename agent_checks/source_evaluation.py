from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlparse

from .reporting import is_official_source_url

_PROVINCIAL_DIRECTION_PATH = (
    "/scj/filing-procedures/provincial/consolidated-civil-provincial-practice-direction"
)
_CURRENT_PATH_ALIASES = {
    "/scj/areas-of-law/civil-court/civil-pd": _PROVINCIAL_DIRECTION_PATH,
}
_URL_IDENTITY_POLICY = {
    "version": "v7",
    "https_only": True,
    "ignore_query_and_fragment": True,
    "elaws_regulation_versions_share_authority_identity": True,
    "elaws_versioned_paths_are_historical": True,
    "civil_form_detail_and_download_paths_share_form_identity": True,
    "civil_form_specific_sources_satisfy_catalogue_identity": True,
    "civil_form_catalogue_does_not_identify_a_specific_form": True,
    "civil_form_catalogue_pages_are_current": True,
    "exact_reviewed_download_urls_are_current": True,
    "justice_laws_domains_and_document_views_share_authority_identity": True,
    "justice_laws_xml_and_document_views_share_authority_identity": True,
    "elaws_api_and_document_views_share_authority_identity": True,
    "percent_encoded_justice_paths_are_canonicalized": True,
    "elaws_short_regulation_paths_share_authority_identity": True,
    "osb_form_pages_and_downloads_share_form_identity": True,
    "osb_form_catalogue_does_not_identify_a_specific_form": True,
    "court_form_digital_signature_downloads_share_form_identity": True,
    "scj_document_pdf_and_word_downloads_share_identity": True,
    "current_path_aliases": _CURRENT_PATH_ALIASES,
}
_URL_IDENTITY_POLICY_BYTES = json.dumps(
    _URL_IDENTITY_POLICY,
    sort_keys=True,
    separators=(",", ":"),
).encode()
URL_IDENTITY_MAP_SHA256 = sha256(
    b"source_evaluation.py\0"
    + Path(__file__).read_bytes()
    + b"\0url-identity-policy\0"
    + _URL_IDENTITY_POLICY_BYTES
).hexdigest()


UrlCurrentness = Literal["current", "stale", "unknown", "invalid"]


@dataclass(frozen=True, slots=True)
class OfficialSourceUrl:
    identity: str
    currentness: UrlCurrentness


def normalized_text(value: object) -> str:
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def searchable_text(value: object) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", normalized_text(value)).split())


def normalized_rule_reference(value: object) -> str:
    normalized = normalized_text(value)
    for prefix in ("provision.rules-", "rule ", "r. "):
        if normalized.startswith(prefix):
            return normalized.removeprefix(prefix)
    return normalized


def metadata_matches(field: str, actual: object, expected: str) -> bool:
    if not isinstance(actual, str):
        return False
    if field in {"consolidation_from", "currency_date"}:
        return _normalized_date(actual) == expected
    if field in {"citation", "last_amendment"}:
        actual_key = re.sub(r"[^a-z0-9]+", "", actual.casefold())
        expected_key = re.sub(r"[^a-z0-9]+", "", expected.casefold())
        if field == "last_amendment":
            return actual_key.removeprefix("oreg") == expected_key.removeprefix("oreg")
        return bool(expected_key) and expected_key in actual_key
    return actual == expected


def has_official_url(value: object) -> bool:
    return isinstance(value, list) and any(
        is_official_source_url(item) for item in value
    )


def has_source_url(value: object, expected: str) -> bool:
    if not isinstance(value, list):
        return False
    wanted = official_source_url(expected)
    return any(
        isinstance(item, str)
        and wanted is not None
        and (actual := official_source_url(item)) is not None
        and _source_identity_matches(actual.identity, wanted.identity)
        for item in value
    )


def source_url_currentness(value: object, expected: str) -> UrlCurrentness:
    if not isinstance(value, list):
        return "invalid"
    wanted = official_source_url(expected)
    if wanted is None:
        return "invalid"
    expected_location = _url_location(expected)
    statuses = {
        (
            "current"
            if actual.currentness == "unknown"
            and _url_location(item) == expected_location
            else actual.currentness
        )
        for item in value
        if isinstance(item, str)
        and (actual := official_source_url(item)) is not None
        and _source_identity_matches(actual.identity, wanted.identity)
    }
    for status in ("current", "unknown", "stale"):
        if status in statuses:
            return status
    return "invalid"


def official_source_url(value: str) -> OfficialSourceUrl | None:
    if not is_official_source_url(value):
        return None
    parsed = urlparse(value)
    host = _canonical_host(parsed.hostname or "")
    path = unquote(parsed.path).rstrip("/").casefold()

    if host == "ontario.ca":
        api_document = re.fullmatch(
            r"/laws/api/v2/legislation/(?:en|fr)/doc-search/"
            r"(?P<kind>statute|regulation)/(?P<identifier>[^/]+)",
            path,
        )
        if api_document is not None:
            return OfficialSourceUrl(
                identity=(
                    f"ontario-{api_document.group('kind')}:"
                    f"{api_document.group('identifier')}"
                ),
                currentness="current",
            )
        statute = re.fullmatch(r"/laws/statute/(?P<identifier>[^/]+)", path)
        if statute is not None:
            return OfficialSourceUrl(
                identity=f"ontario-statute:{statute.group('identifier')}",
                currentness="current",
            )
        regulation = re.fullmatch(r"/laws/regulation/(r?\d+)(?:/v(\d+))?", path)
        if regulation is not None:
            version = regulation.group(2)
            return OfficialSourceUrl(
                identity=(
                    "ontario-regulation:"
                    f"{_canonical_ontario_regulation(regulation.group(1))}"
                ),
                currentness="stale" if version is not None else "current",
            )

    if host == "ontariocourtforms.on.ca":
        civil_form = _ontario_civil_form_number(path)
        if civil_form is not None:
            return OfficialSourceUrl(
                identity=f"ontario-civil-procedure-form:{civil_form}",
                currentness=("current" if path.startswith("/en/") else "unknown"),
            )
        scj_document = _ontario_scj_document(path)
        if scj_document is not None:
            return OfficialSourceUrl(
                identity=f"ontario-scj-document:{scj_document}",
                currentness="current",
            )
        if path.startswith("/en/rules-of-civil-procedure-forms"):
            return OfficialSourceUrl(
                identity="ontario-civil-procedure-forms-catalogue",
                currentness="current",
            )

    if host == "ontariocourts.ca":
        canonical_path = _CURRENT_PATH_ALIASES.get(path, path)
        canonical_path = re.sub(
            r"-digitalsig(?=\.(?:docx?|pdf)$)",
            "",
            canonical_path,
        )
        return OfficialSourceUrl(
            identity=f"ontariocourts.ca:{canonical_path}",
            currentness="current",
        )

    if host == "ised-isde.canada.ca":
        form_number = _osb_form_number(path)
        if form_number is not None:
            return OfficialSourceUrl(
                identity=f"osb-form:{form_number}",
                currentness=(
                    "current"
                    if "/office-superintendent-bankruptcy/en/" in path
                    else "unknown"
                ),
            )

    if host == "laws-lois.justice.gc.ca":
        xml = re.fullmatch(r"/eng/xml/(?P<identifier>[^/]+)\.xml", path)
        if xml is not None:
            return OfficialSourceUrl(
                identity=f"justice-laws-xml:{xml.group('identifier')}",
                currentness="current",
            )
        authority = re.match(r"/eng/(acts|regulations)/([^/]+)", path)
        if authority is not None:
            kind, identifier = authority.groups()
            return OfficialSourceUrl(
                identity=f"justice-laws:{kind}:{identifier}",
                currentness="current",
            )
        return OfficialSourceUrl(
            identity=f"justice-laws:{path}",
            currentness="current",
        )

    return OfficialSourceUrl(
        identity=f"{host}:{path}",
        currentness="current",
    )


def _url_location(value: str) -> tuple[str, str]:
    parsed = urlparse(value)
    return (
        _canonical_host(parsed.hostname or ""),
        unquote(parsed.path).rstrip("/").casefold(),
    )


def _source_identity_matches(actual: str, expected: str) -> bool:
    if actual == expected:
        return True
    justice_prefixes = ("justice-laws:acts:", "justice-laws:regulations:")
    if actual.startswith("justice-laws-xml:") and expected.startswith(
        justice_prefixes
    ):
        return actual.removeprefix("justice-laws-xml:") == expected.rsplit(":", 1)[1]
    if expected.startswith("justice-laws-xml:") and actual.startswith(
        justice_prefixes
    ):
        return expected.removeprefix("justice-laws-xml:") == actual.rsplit(":", 1)[1]
    return expected == "ontario-civil-procedure-forms-catalogue" and actual.startswith(
        "ontario-civil-procedure-form:"
    )


def _canonical_ontario_regulation(value: str) -> str:
    if not value.startswith("r"):
        return value
    digits = value[1:]
    return digits if len(digits) < 3 else f"{digits[:2]}{digits[2:].zfill(4)}"


def _ontario_civil_form_number(path: str) -> str | None:
    static = re.match(
        r"/static/media/uploads/courtforms/civil/([^/]+)(?:/|$)",
        path,
    )
    if static is not None:
        return _canonical_civil_form_number(static.group(1))

    prefix = "/en/rules-of-civil-procedure-forms/"
    if not path.startswith(prefix):
        return None
    detail = path.removeprefix(prefix).split("/", 1)[0]
    if not detail or detail == "pre-formatted-fillable-estates-forms":
        return None
    return _canonical_civil_form_number(detail.removesuffix("-1"))


def _canonical_civil_form_number(value: str) -> str:
    normalized = re.sub(r"(?<=\d)[_-](?=\d)", ".", value.casefold())
    normalized = re.sub(r"[-_]", "", normalized)
    return re.sub(r"^(\d+[a-z])(\d+)$", r"\1.\2", normalized)


def _ontario_scj_document(path: str) -> str | None:
    prefix = "/static/media/uploads/courtforms/scj/other/"
    if not path.startswith(prefix):
        return None
    filename = path.removeprefix(prefix).rsplit("/", 1)[-1]
    stem = re.sub(r"\.(?:docx?|pdf)$", "", filename)
    stem = re.sub(r"[-_](?:acc|accessible)(?=[-_]|$)", "", stem)
    stem = re.sub(r"[-_]en$", "", stem)
    return re.sub(r"[-_]+", "-", stem).strip("-") or None


def _canonical_host(value: str) -> str:
    host = value.casefold().removeprefix("www.")
    if host == "laws.justice.gc.ca":
        return "laws-lois.justice.gc.ca"
    return host


def _osb_form_number(path: str) -> str | None:
    filename = path.rsplit("/", 1)[-1]
    download = re.match(
        r"(?:f|form[-_]?)(\d{1,2})(?:\.(\d+))?(?:[-_.]|$)",
        filename,
    )
    if (
        download is not None
        and "/office-superintendent-bankruptcy/sites/default/files/" in path
        and filename.endswith((".pdf", ".doc", ".docx"))
    ):
        return _form_number(*download.groups())

    if "/office-superintendent-bankruptcy/en/" not in path:
        return None
    page = re.match(r"form-(\d{1,2})([12])?(?:-|$)", filename)
    if page is None:
        return None
    if filename.startswith("form-11-general-sender-identification"):
        return "1.1"
    return _form_number(*page.groups())


def _form_number(whole: str, decimal: str | None) -> str:
    number = str(int(whole))
    return number if decimal is None else f"{number}.{int(decimal)}"


def _normalized_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        pass
    for pattern in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    return value
