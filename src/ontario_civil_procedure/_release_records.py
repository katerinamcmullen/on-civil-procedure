"""Project compiled records into canonical release and search records."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from ._artifacts import canonical_bytes, digest, normalize_search
from ._record_types import RECORD_MODELS
from ._registry_database import ReleaseRecord
from ._rule_structure import (
    is_rule_passage_id,
    is_rule_subrule_id,
)
from .model import (
    AuthorityAnchor,
    CompiledRelease,
    IssueRoom,
    VerifiedRecord,
)


def release_records(compiled: CompiledRelease) -> tuple[ReleaseRecord, ...]:
    """Return every compiled record in stable runtime order."""

    records = tuple(
        record
        for projection in (
            _authority_records(compiled),
            _proposition_records(compiled),
            _premise_records(compiled),
            _issue_records(compiled),
            _form_records(compiled),
            _deadline_records(compiled),
            _calendar_records(compiled),
        )
        for record in projection
    )
    kind_order = {kind: position for position, kind in enumerate(RECORD_MODELS)}
    return tuple(
        sorted(
            records,
            key=lambda record: (kind_order[record.record_kind], record.record_id),
        )
    )


def _authority_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for authority in compiled.authorities:
        provisions_by_id = {
            provision.provision_id: provision
            for provision in authority.provisions
        }
        catalog_by_provision_id = {}
        for provision in authority.provisions:
            ancestor = provision
            seen: set[str] = set()
            while (
                ancestor.catalog is None
                and ancestor.parent_provision_id is not None
                and ancestor.provision_id not in seen
            ):
                seen.add(ancestor.provision_id)
                parent = provisions_by_id.get(ancestor.parent_provision_id)
                if parent is None:
                    break
                ancestor = parent
            if ancestor.catalog is not None:
                catalog_by_provision_id[provision.provision_id] = ancestor.catalog
        subrule_parent_ids = {
            provision.parent_provision_id
            for provision in authority.provisions
            if is_rule_subrule_id(
                provision.provision_id,
                provision.parent_provision_id,
            )
        }
        yield _record(
            "authority",
            authority.authority_id,
            authority,
            exclude={"authority_id", "provisions"},
            display_label=authority.title,
            primary=(authority.title, authority.citation),
            context=(authority.authority_kind.value,),
        )
        for provision in authority.provisions:
            catalog = provision.catalog
            search_catalog = catalog
            if (
                search_catalog is None
                and is_rule_passage_id(
                    provision.provision_id,
                    provision.parent_provision_id,
                )
                and provision.parent_provision_id is not None
            ):
                search_catalog = catalog_by_provision_id.get(provision.provision_id)
            display_label = provision.pinpoint
            primary: tuple[str, ...] = tuple(
                part for part in (provision.pinpoint, provision.heading) if part
            )
            catalog_context: tuple[str, ...] = ()
            if search_catalog is not None:
                display_label = f"{provision.pinpoint} — {search_catalog.title}"
                if catalog is not None or is_rule_subrule_id(
                    provision.provision_id,
                    provision.parent_provision_id,
                ):
                    primary = (provision.pinpoint, search_catalog.title)
                catalog_context = (
                    f"Rule {search_catalog.rule_number}",
                    search_catalog.rule_title,
                    search_catalog.status.value,
                )
            yield _record(
                "provision",
                provision.provision_id,
                provision,
                exclude={"provision_id"},
                display_label=display_label,
                primary=primary,
                aliases=(
                    (provision.heading,)
                    if provision.heading is not None
                    and provision.heading not in primary
                    else ()
                ),
                context=(
                    provision.authority_id,
                    *catalog_context,
                    provision.heading or "",
                    provision.text or "",
                ),
                searchable=provision.provision_id not in subrule_parent_ids,
            )

def _proposition_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for proposition in compiled.propositions:
        yield _record(
            "proposition",
            proposition.proposition_id,
            proposition,
            exclude={"proposition_id"},
            display_label=proposition.statement,
            primary=(proposition.statement,),
            context=(
                proposition.role.value,
                *proposition.issue_ids,
                *_anchor_text(proposition.authority_refs),
            ),
        )


def _premise_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for premise in compiled.premises:
        yield _record(
            "premise",
            premise.premise_id,
            premise,
            exclude={"premise_id"},
            display_label=premise.practitioner_phrasings[0],
            aliases=premise.accepted_phrasings,
            context=(
                premise.determination.value,
                premise.boundary,
                *premise.issue_ids,
                *(condition.fact_key for condition in premise.conditions),
            ),
        )


def _issue_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for issue in compiled.issues:
        yield _record(
            "issue",
            issue.issue_id,
            issue,
            exclude={"issue_id"},
            display_label=issue.name,
            primary=(issue.name,),
            aliases=issue.aliases,
            cues=issue.entry_cues + issue.misconception_cues,
            context=(
                issue.scope,
                *issue.stages,
                *issue.postures,
                *issue.governing_tests,
                *issue.factual_forks,
                *issue.remedies,
                *issue.procedural_consequences,
                *issue.completeness_items,
                *issue.limits,
            ),
        )


def _form_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for form in compiled.forms:
        yield _record(
            "form",
            form.form_id,
            form,
            exclude={"form_id"},
            display_label=f"{form.form_number} — {form.title}",
            primary=(form.form_number, form.title),
            context=(
                *form.language_availability,
                *form.available_formats,
                *form.required_items,
                *_anchor_text(form.rule_refs),
            ),
        )


def _deadline_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for deadline in compiled.deadlines:
        yield _record(
            "deadline",
            deadline.deadline_id,
            deadline,
            exclude={"deadline_id"},
            display_label=deadline.name,
            primary=(deadline.name,),
            context=(
                deadline.trigger_kind,
                deadline.calendar_id,
                *deadline.issue_ids,
                *deadline.exception_issue_ids,
                *deadline.proposition_ids,
                *deadline.required_inputs,
                *_anchor_text(deadline.governing_refs),
            ),
        )


def _calendar_records(compiled: CompiledRelease) -> Iterator[ReleaseRecord]:
    for calendar in compiled.calendars:
        yield _record(
            "calendar",
            calendar.calendar_id,
            calendar,
            exclude={"calendar_id"},
            display_label=calendar.name,
            primary=(calendar.name, calendar.jurisdiction),
            context=(
                calendar.starts_on.isoformat(),
                calendar.ends_on.isoformat(),
                *_anchor_text(calendar.governing_refs),
            ),
        )


def _anchor_text(anchors: Sequence[AuthorityAnchor]) -> tuple[str, ...]:
    return tuple(
        " ".join(
            part
            for part in (
                anchor.authority_id,
                anchor.provision_id,
                anchor.pinpoint,
            )
            if part is not None
        )
        for anchor in anchors
    )


def _record(
    record_kind: str,
    record_id: str,
    value: VerifiedRecord,
    *,
    exclude: set[str],
    display_label: str,
    primary: tuple[str, ...] = (),
    aliases: tuple[str, ...] = (),
    cues: tuple[str, ...] = (),
    context: tuple[str, ...] = (),
    searchable: bool = True,
) -> ReleaseRecord:
    payload = value.model_dump(mode="json", exclude=exclude)
    identity = {
        "record_kind": record_kind,
        "record_id": record_id,
        "payload": payload,
    }
    coverage = value.coverage.value if isinstance(value, IssueRoom) else None
    return ReleaseRecord(
        record_kind=record_kind,
        record_id=record_id,
        content_id=digest(canonical_bytes(identity)),
        payload=payload,
        verification_status=str(value.verification_status),
        coverage_status=coverage,
        display_label=display_label,
        primary_text=normalize_search(" ".join(primary)),
        aliases_text=normalize_search(" ".join(aliases)),
        cues_text=normalize_search(" ".join(cues)),
        context_text=normalize_search(" ".join(context)),
        searchable=searchable,
    )
