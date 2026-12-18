"""Collect exact records attached to one selected issue room."""

from __future__ import annotations

from dataclasses import dataclass

from ._registry_contracts import LinkedRecord
from .model import (
    AuthorityMetadata,
    CalculationCalendar,
    DeadlineFormula,
    Form,
    PremiseCheck,
    Proposition,
    PropositionRole,
    Provision,
    VerifiedRecord,
)
from .packets import PropositionGroups
from .registry import IssueAttachment, Registry


@dataclass(frozen=True, slots=True)
class GroundedMaterial:
    propositions: tuple[Proposition, ...]
    proposition_groups: PropositionGroups
    provisions: tuple[Provision, ...]
    authorities: tuple[AuthorityMetadata, ...]
    forms: tuple[Form, ...]
    deadlines: tuple[DeadlineFormula, ...]
    calendars: tuple[CalculationCalendar, ...]

    @property
    def dated_records(self) -> tuple[VerifiedRecord, ...]:
        return (
            *self.propositions,
            *self.provisions,
            *self.authorities,
            *self.forms,
            *self.deadlines,
            *self.calendars,
        )


def collect_grounded_material(
    registry: Registry,
    attachments: tuple[IssueAttachment, ...],
    premises: tuple[PremiseCheck, ...],
    *,
    additional_records: tuple[LinkedRecord, ...] = (),
) -> GroundedMaterial:
    records = (
        *additional_records,
        *(attachment.record for attachment in attachments),
    )
    deadlines = tuple(
        sorted(
            {
                record.deadline_id: record
                for record in records
                if isinstance(record, DeadlineFormula)
            }.values(),
            key=lambda item: item.deadline_id,
        )
    )
    forms = tuple(
        {
            record.form_id: record for record in records if isinstance(record, Form)
        }.values()
    )
    proposition_ids = {
        record.proposition_id for record in records if isinstance(record, Proposition)
    }
    proposition_ids.update(
        proposition_id
        for premise in premises
        for proposition_id in premise.proposition_ids
    )
    proposition_ids.update(
        proposition_id
        for formula in deadlines
        for proposition_id in formula.proposition_ids
    )
    propositions = tuple(
        registry.proposition(proposition_id)
        for proposition_id in sorted(proposition_ids)
    )
    calendars = tuple(
        registry.calendar(calendar_id)
        for calendar_id in sorted({formula.calendar_id for formula in deadlines})
    )
    provisions, authorities = _source_records(
        registry,
        records,
        propositions,
        forms,
        deadlines,
        calendars,
    )
    return GroundedMaterial(
        propositions=propositions,
        proposition_groups=group_propositions(propositions),
        provisions=provisions,
        authorities=authorities,
        forms=forms,
        deadlines=deadlines,
        calendars=calendars,
    )


def _source_records(
    registry: Registry,
    records: tuple[LinkedRecord, ...],
    propositions: tuple[Proposition, ...],
    forms: tuple[Form, ...],
    deadlines: tuple[DeadlineFormula, ...],
    calendars: tuple[CalculationCalendar, ...],
) -> tuple[tuple[Provision, ...], tuple[AuthorityMetadata, ...]]:
    provision_ids = {
        record.provision_id for record in records if isinstance(record, Provision)
    }
    authority_ids = {
        record.authority_id
        for record in records
        if isinstance(record, AuthorityMetadata)
    }
    anchors = [
        anchor for proposition in propositions for anchor in proposition.authority_refs
    ]
    anchors.extend(anchor for form in forms for anchor in form.rule_refs)
    anchors.extend(anchor for form in forms for anchor in form.content_refs)
    anchors.extend(anchor for formula in deadlines for anchor in formula.governing_refs)
    anchors.extend(
        anchor for calendar in calendars for anchor in calendar.governing_refs
    )
    provision_ids.update(
        anchor.provision_id for anchor in anchors if anchor.provision_id is not None
    )
    authority_ids.update(anchor.authority_id for anchor in anchors)

    provisions = registry._provisions_in_source_order(provision_ids)
    authority_ids.update(provision.authority_id for provision in provisions)
    authorities = tuple(
        registry.authority(authority_id) for authority_id in sorted(authority_ids)
    )
    return provisions, authorities


def group_propositions(
    propositions: tuple[Proposition, ...],
) -> PropositionGroups:
    return PropositionGroups(
        governing=tuple(
            item for item in propositions if item.role is PropositionRole.GOVERNING
        ),
        supporting=tuple(
            item for item in propositions if item.role is PropositionRole.SUPPORTING
        ),
        limiting=tuple(
            item for item in propositions if item.role is PropositionRole.LIMITING
        ),
        contrary=tuple(
            item for item in propositions if item.role is PropositionRole.CONTRARY
        ),
        exception=tuple(
            item for item in propositions if item.role is PropositionRole.EXCEPTION
        ),
        context=tuple(
            item for item in propositions if item.role is PropositionRole.CONTEXT
        ),
    )


def propositions_for_provisions(
    registry: Registry,
    provisions: tuple[Provision, ...],
) -> tuple[Proposition, ...]:
    """Collect each proposition anchored to any supplied provision once."""

    return registry.propositions_for_provisions(
        tuple(provision.provision_id for provision in provisions)
    )
