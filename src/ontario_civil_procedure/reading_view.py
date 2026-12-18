"""Readable retrieval output with full source text and reviewed statements."""

from __future__ import annotations

import json
from typing import Any

_REVIEW = (
    "as_of_date",
    "verified_on",
    "verification_status",
    "official_source",
    "effective_on",
    "effective_until",
)
_INTERNAL = {
    "text_sha256",
    "retrieval_score",
    "matched_fields",
    "matches",
    "normalized_query",
}
_RECORDS = (
    ("authority_id", "authority_kind", "Authority"),
    ("provision_id", "text_sha256", "Source"),
    ("proposition_id", "statement", "Statement"),
    ("form_id", "form_number", "Form"),
)


def reading_view(payload: dict[str, Any]) -> str:
    """Render exact material once; omit index diagnostics and reverse membership.

    This is a presentation of retrieved records, not a summary of source text.
    Direct Python readers retain their canonical structured records.
    """
    if payload.get("schema_version") == "calculation-basis/1":
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    seen: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
    reviews: dict[str, str] = {}
    lines = [
        "Retrieved material. Sources and reviewed statements are verbatim. Review labels refer to the provenance table below. Use the canonical IDs required by each reader."
    ]

    def scalar(value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    def review(value: dict[str, Any]) -> str:
        data = {
            key: value[key]
            for key in _REVIEW
            if key in value and value[key] is not None
        }
        if not data:
            return ""
        key = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if key not in reviews:
            reviews[key] = f"V{len(reviews) + 1}"
        return reviews[key]

    def emit(value: Any, label: str = "", depth: int = 0) -> None:
        if isinstance(value, dict):
            spec = next((s for s in _RECORDS if s[0] in value and s[1] in value), None)
            if spec:
                id_key, _, kind = spec
                canonical = value[id_key]
                identity = (id_key, canonical)
                if identity in seen:
                    prior_label, prior = seen[identity]
                    if prior != value:
                        raise ValueError("conflicting record bodies in one result")
                    lines.append(f"{label}: see {prior_label} ({canonical}).")
                    return
                name = f"{kind} {len(seen) + 1}"
                seen[identity] = (name, value)
                title = value.get("pinpoint", value.get("title", value.get("role", "")))
                lines.append(
                    f"\n{name}: {title} | {canonical} | review {review(value)}"
                )
                if kind == "Source":
                    for key in (
                        "authority_id",
                        "parent_provision_id",
                        "heading",
                        "official_locator",
                    ):
                        if value.get(key) is not None:
                            lines.append(f"{key}: {scalar(value[key])}")
                    catalog = value.get("catalog")
                    if catalog:
                        emit(catalog, "Catalog", depth + 1)
                    if value.get("text") is not None:
                        lines.append(value["text"])
                    else:
                        lines.append("No source text in this record.")
                    return
                if kind == "Statement":
                    lines.append(value["statement"])
                    emit(value["authority_refs"], "Source references", depth + 1)
                    return
                if kind == "Form":
                    for key, item in value.items():
                        if key not in {*_REVIEW, "form_id", "title", "issue_ids"}:
                            emit(item, key, depth + 1)
                    return
                for key, item in value.items():
                    if key not in {*_REVIEW, "authority_id", "title"}:
                        emit(item, key, depth + 1)
                return
            provenance = review(value)
            if label:
                lines.append(
                    f"{label}" + (f" | review {provenance}" if provenance else "") + ":"
                )
            elif provenance:
                lines.append(f"Review {provenance}")
            for key, item in value.items():
                if key in _INTERNAL or key in _REVIEW:
                    continue
                emit(item, key, depth + 1)
        elif isinstance(value, (list, tuple)):
            if not value:
                return
            if all(not isinstance(item, (dict, list, tuple)) for item in value):
                lines.append(label + ": " + "; ".join(scalar(item) for item in value))
            else:
                for index, item in enumerate(value, start=1):
                    emit(item, f"{label} {index}", depth + 1)
        elif value is not None:
            lines.append((label + ": " if label else "") + scalar(value))

    emit(payload)
    provenance = (
        [
            "Review provenance (each label applies only to the records naming it):",
            *(name + ": " + data for data, name in reviews.items()),
        ]
        if reviews
        else []
    )
    return "\n".join([lines[0], *provenance, *lines[1:]])
