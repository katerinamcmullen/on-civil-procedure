"""One private catalog of authored and generated record kinds."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel

from ._rules_catalog import RuleGroup
from .model import (
    Authority,
    CalculationCalendar,
    DeadlineFormula,
    Form,
    IssueRoom,
    PremiseCheck,
    Proposition,
    Provision,
)


@dataclass(frozen=True, slots=True)
class _RecordType:
    kind: str | None
    source_directory: str | None
    model: type[BaseModel]
    id_field: str


_RECORD_TYPES = (
    _RecordType("authority", "authorities", Authority, "authority_id"),
    _RecordType(None, "rule_groups", RuleGroup, "rule_group_id"),
    _RecordType("provision", None, Provision, "provision_id"),
    _RecordType("proposition", "propositions", Proposition, "proposition_id"),
    _RecordType("premise", "premises", PremiseCheck, "premise_id"),
    _RecordType("issue", "palace", IssueRoom, "issue_id"),
    _RecordType("form", "forms", Form, "form_id"),
    _RecordType("deadline", "deadlines", DeadlineFormula, "deadline_id"),
    _RecordType("calendar", "calendars", CalculationCalendar, "calendar_id"),
)

RECORD_MODELS = {
    item.kind: (item.model, item.id_field)
    for item in _RECORD_TYPES
    if item.kind is not None
}
SOURCE_MODELS = tuple(
    (item.source_directory, item.model, item.id_field)
    for item in _RECORD_TYPES
    if item.source_directory is not None
)
RECORD_KIND_ORDER = tuple(RECORD_MODELS)
