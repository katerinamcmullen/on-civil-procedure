"""Validate relationships after every source record has parsed successfully."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import TypeVar

from pydantic import BaseModel

from .model import (
    Authority,
    AuthorityAnchor,
    CalculationCalendar,
    CompiledRelease,
    CoverageStatus,
    DeadlineFormula,
    Form,
    IssueRoom,
    PalaceEdge,
    PalaceRelation,
    PremiseCheck,
    Proposition,
    Provision,
    TargetKind,
    VerificationStatus,
    VerifiedRecord,
)


@dataclass(frozen=True, slots=True)
class CompilationIssue:
    """One source-located reason a release was refused."""

    code: str
    source: str
    message: str
    record_id: str | None = None
    field: str | None = None

    def __str__(self) -> str:
        location = self.source
        if self.field:
            location += f":{self.field}"
        subject = f" ({self.record_id})" if self.record_id else ""
        return f"[{self.code}] {location}{subject}: {self.message}"


_ISSUE_RELATIONS = {
    PalaceRelation.PART_OF,
    PalaceRelation.PREREQUISITE_FOR,
    PalaceRelation.ALTERNATIVE_TO,
    PalaceRelation.EXCEPTION_TO,
    PalaceRelation.AFFECTS,
    PalaceRelation.REMEDY_FOR,
}
_ALLOWED_EDGE_TARGETS: dict[PalaceRelation, set[TargetKind]] = {
    **{relation: {TargetKind.ISSUE} for relation in _ISSUE_RELATIONS},
    PalaceRelation.GOVERNED_BY: {TargetKind.AUTHORITY, TargetKind.PROVISION},
    PalaceRelation.SUPPORTED_BY: {TargetKind.PROPOSITION},
    PalaceRelation.USES_FORM: {TargetKind.FORM},
    PalaceRelation.TRIGGERS_DEADLINE: {TargetKind.DEADLINE},
}


SourceMaps = Mapping[str, Mapping[str, str]]
ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class _ReleaseIndex:
    authorities: dict[str, Authority]
    provisions: dict[str, Provision]
    rule_groups: dict[str, Provision]
    propositions: dict[str, Proposition]
    rooms: dict[str, IssueRoom]
    forms: dict[str, Form]
    deadlines: dict[str, DeadlineFormula]
    calendars: dict[str, CalculationCalendar]

    @classmethod
    def build(cls, release: CompiledRelease) -> _ReleaseIndex:
        authorities = {item.authority_id: item for item in release.authorities}
        provisions = {
            provision.provision_id: provision
            for authority in release.authorities
            for provision in authority.provisions
        }
        return cls(
            authorities=authorities,
            provisions=provisions,
            rule_groups=_rule_group_index(provisions.values()),
            propositions={item.proposition_id: item for item in release.propositions},
            rooms={item.issue_id: item for item in release.issues},
            forms={item.form_id: item for item in release.forms},
            deadlines={item.deadline_id: item for item in release.deadlines},
            calendars={item.calendar_id: item for item in release.calendars},
        )

    def targets(self) -> dict[TargetKind, Mapping[str, BaseModel]]:
        return {
            TargetKind.ISSUE: self.rooms,
            TargetKind.AUTHORITY: self.authorities,
            TargetKind.PROVISION: self.provisions,
            TargetKind.PROPOSITION: self.propositions,
            TargetKind.FORM: self.forms,
            TargetKind.DEADLINE: self.deadlines,
        }


def _rule_group_index(provisions: Iterable[Provision]) -> dict[str, Provision]:
    indexed: dict[str, Provision] = {}
    authorities: dict[str, set[str]] = {}
    for provision in provisions:
        if provision.catalog is None:
            continue
        number = provision.catalog.rule_number
        qualified = f"{provision.authority_id}:{number}"
        indexed.setdefault(qualified, provision)
        authorities.setdefault(number, set()).add(provision.authority_id)
    for number, authority_ids in authorities.items():
        if len(authority_ids) == 1:
            authority_id = next(iter(authority_ids))
            indexed[number] = indexed[f"{authority_id}:{number}"]
    return indexed


def relationship_issues(
    release: CompiledRelease,
    source_maps: SourceMaps,
) -> tuple[CompilationIssue, ...]:
    """Return every invalid cross-record relationship in deterministic order."""

    return _RelationshipValidator(release, source_maps).validate()


class _RelationshipValidator:
    def __init__(self, release: CompiledRelease, source_maps: SourceMaps) -> None:
        self.release = release
        self.sources = source_maps
        self.index = _ReleaseIndex.build(release)
        self.issues: list[CompilationIssue] = []

    def validate(self) -> tuple[CompilationIssue, ...]:
        self._check_provision_parents()
        self._check_propositions()
        self._check_premises()
        self._check_forms()
        self._check_calendars()
        self._check_deadlines()
        self._check_rooms()
        return tuple(self.issues)

    def _source(self, directory: str, record_id: str) -> str:
        return self.sources[directory][record_id]

    def _check_provision_parents(self) -> None:
        for authority in self.release.authorities:
            source = self._source("authorities", authority.authority_id)
            for provision in authority.provisions:
                self._check_provision_parent(provision, source)

    def _check_provision_parent(self, provision: Provision, source: str) -> None:
        authority = self.index.authorities[provision.authority_id]
        if (
            provision.verification_status is VerificationStatus.VERIFIED
            and authority.verification_status is not VerificationStatus.VERIFIED
        ):
            self.issues.append(
                CompilationIssue(
                    code="unverified_provision_authority",
                    source=source,
                    record_id=provision.provision_id,
                    field="authority_id",
                    message="a verified provision requires a verified authority",
                )
            )
        if provision.as_of_date != authority.as_of_date:
            self.issues.append(
                CompilationIssue(
                    code="provision_currency_mismatch",
                    source=source,
                    record_id=provision.provision_id,
                    field="as_of_date",
                    message=(
                        "a provision must use its authority's source currency date "
                        f"({authority.as_of_date})"
                    ),
                )
            )
        if provision.parent_provision_id is None:
            return
        parent = _require_ref(
            provision.parent_provision_id,
            self.index.provisions,
            source,
            provision.provision_id,
            "parent_provision_id",
            "parent provision",
            self.issues,
        )
        if parent is None:
            return
        if parent.authority_id != provision.authority_id:
            self.issues.append(
                CompilationIssue(
                    code="wrong_authority_parent",
                    source=source,
                    record_id=provision.provision_id,
                    field="parent_provision_id",
                    message=(
                        f"parent provision {parent.provision_id} belongs to "
                        f"authority {parent.authority_id}"
                    ),
                )
            )
        if not self._has_root_ancestor(provision, parent):
            self.issues.append(
                CompilationIssue(
                    code="invalid_provision_parent",
                    source=source,
                    record_id=provision.provision_id,
                    field="parent_provision_id",
                    message=(
                        "a nested provision parent chain must reach a top-level "
                        "provision without a cycle"
                    ),
                )
            )
        if (
            provision.verification_status is VerificationStatus.VERIFIED
            and parent.verification_status is not VerificationStatus.VERIFIED
        ):
            self.issues.append(
                CompilationIssue(
                    code="unverified_provision_parent",
                    source=source,
                    record_id=provision.provision_id,
                    field="parent_provision_id",
                    message="a verified curated provision requires a verified parent",
                )
            )

    def _has_root_ancestor(
        self,
        provision: Provision,
        parent: Provision,
    ) -> bool:
        seen = {provision.provision_id}
        ancestor = parent
        while True:
            if ancestor.provision_id in seen:
                return False
            seen.add(ancestor.provision_id)
            if ancestor.parent_provision_id is None:
                return True
            next_ancestor = self.index.provisions.get(ancestor.parent_provision_id)
            if next_ancestor is None:
                return False
            ancestor = next_ancestor

    def _check_propositions(self) -> None:
        for proposition in self.release.propositions:
            source = self._source("propositions", proposition.proposition_id)
            anchor_statuses = self._check_anchors(
                proposition.authority_refs,
                source,
                proposition.proposition_id,
                "authority_refs",
            )
            rooms = _linked_values(
                proposition.issue_ids,
                self.index.rooms,
                source,
                proposition.proposition_id,
                "issue_ids",
                "issue",
                self.issues,
            )
            for position, room in rooms:
                if room.verification_status is VerificationStatus.VERIFIED:
                    self._check_room_dependency(
                        room,
                        proposition,
                        source,
                        f"issue_ids.{position}",
                    )
            if proposition.verification_status is VerificationStatus.VERIFIED:
                self._check_verified_proposition(
                    proposition,
                    source,
                    anchor_statuses,
                    rooms,
                )

    def _check_verified_proposition(
        self,
        proposition: Proposition,
        source: str,
        anchor_statuses: list[bool | None],
        rooms: list[tuple[int, IssueRoom]],
    ) -> None:
        if None not in anchor_statuses and not all(anchor_statuses):
            self.issues.append(
                CompilationIssue(
                    code="unverified_proposition_basis",
                    source=source,
                    record_id=proposition.proposition_id,
                    field="authority_refs",
                    message=(
                        "a verified proposition requires every declared exact "
                        "authority anchor to be verified"
                    ),
                )
            )
        for position, anchor in enumerate(proposition.authority_refs):
            anchored_record = self._anchored_record(anchor)
            self._check_basis_date(
                proposition,
                proposition.proposition_id,
                anchored_record,
                source,
                f"authority_refs.{position}",
                "stale_proposition_basis",
                "verified proposition",
                "authority",
            )
        for position, room in rooms:
            if _room_is_reviewed(room):
                continue
            self.issues.append(
                CompilationIssue(
                    code="unreviewed_proposition_room",
                    source=source,
                    record_id=proposition.proposition_id,
                    field=f"issue_ids.{position}",
                    message=(
                        "a verified proposition requires a reviewed and verified "
                        f"issue room: {room.issue_id}"
                    ),
                )
            )

    def _check_premises(self) -> None:
        for premise in self.release.premises:
            source = self._source("premises", premise.premise_id)
            rooms = _linked_values(
                premise.issue_ids,
                self.index.rooms,
                source,
                premise.premise_id,
                "issue_ids",
                "issue",
                self.issues,
            )
            propositions = _linked_values(
                premise.proposition_ids,
                self.index.propositions,
                source,
                premise.premise_id,
                "proposition_ids",
                "proposition",
                self.issues,
            )
            if premise.verification_status is VerificationStatus.VERIFIED:
                self._check_verified_premise(
                    premise,
                    source,
                    rooms,
                    propositions,
                )

    def _check_verified_premise(
        self,
        premise: PremiseCheck,
        source: str,
        rooms: list[tuple[int, IssueRoom]],
        propositions: list[tuple[int, Proposition]],
    ) -> None:
        for position, room in rooms:
            if _room_is_reviewed(room):
                continue
            self._premise_dependency_issue(
                premise,
                source,
                f"issue_ids.{position}",
                f"reviewed and verified issue room: {room.issue_id}",
            )
        for position, proposition in propositions:
            field = f"proposition_ids.{position}"
            if proposition.verification_status is not VerificationStatus.VERIFIED:
                self._premise_dependency_issue(
                    premise,
                    source,
                    field,
                    f"verified proposition: {proposition.proposition_id}",
                )
                continue
            self._check_basis_date(
                premise,
                premise.premise_id,
                proposition,
                source,
                field,
                "stale_premise_basis",
                "verified premise",
                "proposition",
            )

    def _premise_dependency_issue(
        self,
        premise: PremiseCheck,
        source: str,
        field: str,
        dependency: str,
    ) -> None:
        self.issues.append(
            CompilationIssue(
                code="unverified_premise_dependency",
                source=source,
                record_id=premise.premise_id,
                field=field,
                message=f"a verified premise requires a {dependency}",
            )
        )

    def _check_forms(self) -> None:
        for form in self.release.forms:
            source = self._source("forms", form.form_id)
            for field, anchors in (
                ("rule_refs", form.rule_refs),
                ("content_refs", form.content_refs),
            ):
                anchor_statuses = self._check_anchors(
                    anchors,
                    source,
                    form.form_id,
                    field,
                )
                if form.verification_status is VerificationStatus.VERIFIED:
                    if None not in anchor_statuses and not all(anchor_statuses):
                        self.issues.append(
                            CompilationIssue(
                                code="unverified_form_basis",
                                source=source,
                                record_id=form.form_id,
                                field=field,
                                message=(
                                    "a verified form requires every declared "
                                    "source anchor to be verified"
                                ),
                            )
                        )
                    for position, anchor in enumerate(anchors):
                        self._check_basis_date(
                            form,
                            form.form_id,
                            self._anchored_record(anchor),
                            source,
                            f"{field}.{position}",
                            "stale_form_basis",
                            "verified form record",
                            "authority",
                        )
            rooms = _linked_values(
                form.issue_ids,
                self.index.rooms,
                source,
                form.form_id,
                "issue_ids",
                "issue",
                self.issues,
            )
            for position, room in rooms:
                if room.verification_status is VerificationStatus.VERIFIED:
                    self._check_room_dependency(
                        room,
                        form,
                        source,
                        f"issue_ids.{position}",
                    )

    def _check_deadlines(self) -> None:
        for formula in self.release.deadlines:
            self._check_deadline(formula)

    def _check_calendars(self) -> None:
        for calendar in self.release.calendars:
            source = self._source("calendars", calendar.calendar_id)
            anchor_statuses = self._check_anchors(
                calendar.governing_refs,
                source,
                calendar.calendar_id,
                "governing_refs",
            )
            if calendar.verification_status is not VerificationStatus.VERIFIED:
                continue
            if None not in anchor_statuses and not all(anchor_statuses):
                self.issues.append(
                    CompilationIssue(
                        code="unverified_calendar_basis",
                        source=source,
                        record_id=calendar.calendar_id,
                        field="governing_refs",
                        message=(
                            "a verified calendar requires every declared "
                            "authority anchor to be verified"
                        ),
                    )
                )
            for position, anchor in enumerate(calendar.governing_refs):
                self._check_basis_date(
                    calendar,
                    calendar.calendar_id,
                    self._anchored_record(anchor),
                    source,
                    f"governing_refs.{position}",
                    "stale_calendar_basis",
                    "verified calendar",
                    "governing authority",
                )

    def _check_deadline(self, formula: DeadlineFormula) -> None:
        source = self._source("deadlines", formula.deadline_id)
        anchor_statuses = self._check_anchors(
            formula.governing_refs,
            source,
            formula.deadline_id,
            "governing_refs",
        )
        propositions = _linked_values(
            formula.proposition_ids,
            self.index.propositions,
            source,
            formula.deadline_id,
            "proposition_ids",
            "proposition",
            self.issues,
        )
        rooms = _linked_values(
            formula.issue_ids + formula.exception_issue_ids,
            self.index.rooms,
            source,
            formula.deadline_id,
            "issue_refs",
            "issue",
            self.issues,
        )
        calendar = _require_ref(
            formula.calendar_id,
            self.index.calendars,
            source,
            formula.deadline_id,
            "calendar_id",
            "calendar",
            self.issues,
        )
        if not formula.calculation_allowed:
            return
        for position, anchor in enumerate(formula.governing_refs):
            self._check_basis_date(
                formula,
                formula.deadline_id,
                self._anchored_record(anchor),
                source,
                f"governing_refs.{position}",
                "stale_deadline_basis",
                "calculable deadline",
                "governing authority",
            )
        for position, proposition in propositions:
            self._check_basis_date(
                formula,
                formula.deadline_id,
                proposition,
                source,
                f"proposition_ids.{position}",
                "stale_deadline_basis",
                "calculable deadline",
                "proposition",
            )
        self._check_basis_date(
            formula,
            formula.deadline_id,
            calendar,
            source,
            "calendar_id",
            "stale_deadline_basis",
            "calculable deadline",
            "calendar",
        )
        reasons = _calculation_blockers(
            formula,
            anchor_statuses,
            tuple(item for _, item in propositions),
            tuple(item for _, item in rooms),
            calendar,
        )
        if reasons:
            self.issues.append(
                CompilationIssue(
                    code="unsafe_calculable_formula",
                    source=source,
                    record_id=formula.deadline_id,
                    field="calculation_allowed",
                    message="; ".join(reasons),
                )
            )

    def _check_rooms(self) -> None:
        target_indexes = self.index.targets()
        for room in self.release.issues:
            source = self._source("palace", room.issue_id)
            rule_group_refs = tuple(
                (
                    f"{room.rule_authority_id}:{number}"
                    if room.rule_authority_id is not None
                    else number
                )
                for number in room.rule_groups
            )
            rule_groups = _linked_values(
                rule_group_refs,
                self.index.rule_groups,
                source,
                room.issue_id,
                "rule_groups",
                "Rule group",
                self.issues,
            )
            if room.verification_status is VerificationStatus.VERIFIED:
                for position, rule_group in rule_groups:
                    self._check_room_dependency(
                        room,
                        rule_group,
                        source,
                        f"rule_groups.{position}",
                    )
            for position, edge in enumerate(room.edges):
                self._check_room_edge(
                    room,
                    edge,
                    position,
                    source,
                    target_indexes,
                )

    def _check_room_edge(
        self,
        room: IssueRoom,
        edge: PalaceEdge,
        position: int,
        source: str,
        target_indexes: Mapping[TargetKind, Mapping[str, BaseModel]],
    ) -> None:
        if edge.relation is PalaceRelation.SUPPORTED_BY:
            self.issues.append(
                CompilationIssue(
                    code="derived_proposition_membership",
                    source=source,
                    record_id=room.issue_id,
                    field=f"edges.{position}",
                    message=(
                        "proposition membership is derived from the proposition's "
                        "issue_ids"
                    ),
                )
            )
            return
        if edge.relation is PalaceRelation.USES_FORM:
            self.issues.append(
                CompilationIssue(
                    code="derived_form_membership",
                    source=source,
                    record_id=room.issue_id,
                    field=f"edges.{position}",
                    message="form membership is derived from the form's issue_ids",
                )
            )
            return
        if edge.target_kind not in _ALLOWED_EDGE_TARGETS[edge.relation]:
            allowed = ", ".join(
                sorted(item.value for item in _ALLOWED_EDGE_TARGETS[edge.relation])
            )
            self.issues.append(
                CompilationIssue(
                    code="invalid_edge_target",
                    source=source,
                    record_id=room.issue_id,
                    field=f"edges.{position}.target_kind",
                    message=f"{edge.relation.value} requires target kind: {allowed}",
                )
            )
            return
        target = _require_ref(
            edge.target_id,
            target_indexes[edge.target_kind],
            source,
            room.issue_id,
            f"edges.{position}.target_id",
            edge.target_kind.value,
            self.issues,
        )
        if (
            room.verification_status is VerificationStatus.VERIFIED
            and edge.target_kind is not TargetKind.ISSUE
            and isinstance(target, VerifiedRecord)
        ):
            self._check_room_dependency(
                room,
                target,
                source,
                f"edges.{position}.target_id",
            )
        if edge.target_kind is TargetKind.ISSUE and edge.target_id == room.issue_id:
            self.issues.append(
                CompilationIssue(
                    code="self_relation",
                    source=source,
                    record_id=room.issue_id,
                    field=f"edges.{position}.target_id",
                    message="an issue room cannot relate to itself",
                )
            )

    def _check_room_dependency(
        self,
        room: IssueRoom,
        dependency: VerifiedRecord,
        source: str,
        field: str,
    ) -> None:
        if dependency.verification_status is not VerificationStatus.VERIFIED:
            self.issues.append(
                CompilationIssue(
                    code="unverified_room_dependency",
                    source=source,
                    record_id=room.issue_id,
                    field=field,
                    message="a verified room requires a verified attached record",
                )
            )
        self._check_basis_date(
            room,
            room.issue_id,
            dependency,
            source,
            field,
            "stale_room_dependency",
            "verified room",
            "attached record",
        )

    def _check_anchors(
        self,
        anchors: Sequence[AuthorityAnchor],
        source: str,
        record_id: str,
        field_prefix: str,
    ) -> list[bool | None]:
        return [
            self._check_anchor(
                anchor,
                source,
                record_id,
                f"{field_prefix}.{position}",
            )
            for position, anchor in enumerate(anchors)
        ]

    def _check_anchor(
        self,
        anchor: AuthorityAnchor,
        source: str,
        record_id: str,
        field: str,
    ) -> bool | None:
        authority = _require_ref(
            anchor.authority_id,
            self.index.authorities,
            source,
            record_id,
            f"{field}.authority_id",
            "authority",
            self.issues,
        )
        if authority is None:
            return None
        if anchor.provision_id is None:
            return authority.verification_status is VerificationStatus.VERIFIED
        provision = _require_ref(
            anchor.provision_id,
            self.index.provisions,
            source,
            record_id,
            f"{field}.provision_id",
            "provision",
            self.issues,
        )
        if provision is None:
            return None
        if provision.authority_id != anchor.authority_id:
            self.issues.append(
                CompilationIssue(
                    code="wrong_authority_parent",
                    source=source,
                    record_id=record_id,
                    field=f"{field}.provision_id",
                    message=(
                        f"provision {anchor.provision_id} belongs to authority "
                        f"{provision.authority_id}"
                    ),
                )
            )
            return None
        if anchor.pinpoint is not None and anchor.pinpoint != provision.pinpoint:
            self.issues.append(
                CompilationIssue(
                    code="pinpoint_mismatch",
                    source=source,
                    record_id=record_id,
                    field=f"{field}.pinpoint",
                    message=(
                        "anchor pinpoint does not match provision "
                        f"{anchor.provision_id}"
                    ),
                )
            )
            return None
        return (
            authority.verification_status is VerificationStatus.VERIFIED
            and provision.verification_status is VerificationStatus.VERIFIED
        )

    def _anchored_record(self, anchor: AuthorityAnchor) -> VerifiedRecord | None:
        if anchor.provision_id is not None:
            return self.index.provisions.get(anchor.provision_id)
        return self.index.authorities.get(anchor.authority_id)

    def _check_basis_date(
        self,
        record: VerifiedRecord,
        record_id: str,
        dependency: VerifiedRecord | None,
        source: str,
        field: str,
        code: str,
        subject: str,
        dependency_kind: str,
    ) -> None:
        if dependency is None:
            return
        basis_date = self._legal_basis_date(dependency)
        if record.as_of_date >= basis_date:
            return
        self.issues.append(
            CompilationIssue(
                code=code,
                source=source,
                record_id=record_id,
                field=field,
                message=(
                    f"{subject} predates its current {dependency_kind} basis "
                    f"({basis_date})"
                ),
            )
        )

    def _legal_basis_date(self, dependency: VerifiedRecord) -> date:
        if isinstance(dependency, Authority):
            authority = dependency
        elif isinstance(dependency, Provision):
            authority = self.index.authorities[dependency.authority_id]
        else:
            return dependency.as_of_date
        return authority.consolidation_from or dependency.as_of_date


def _room_is_reviewed(room: IssueRoom) -> bool:
    return (
        room.verification_status is VerificationStatus.VERIFIED
        and room.coverage is CoverageStatus.REVIEWED
    )


def _calculation_blockers(
    formula: DeadlineFormula,
    anchor_statuses: Sequence[bool | None],
    propositions: Sequence[Proposition],
    rooms: Sequence[IssueRoom],
    calendar: CalculationCalendar | None,
) -> list[str]:
    reasons: list[str] = []
    if formula.verification_status is not VerificationStatus.VERIFIED:
        reasons.append("the formula needs review")
    if None not in anchor_statuses and not all(anchor_statuses):
        reasons.append("a governing authority anchor needs review")
    if any(
        item.verification_status is not VerificationStatus.VERIFIED
        for item in propositions
    ):
        reasons.append("a proposition needs review")
    if (
        calendar is not None
        and calendar.verification_status is not VerificationStatus.VERIFIED
    ):
        reasons.append("the calculation calendar needs review")
    if any(not _room_is_reviewed(room) for room in rooms):
        reasons.append("a linked issue room is not reviewed and verified")
    return reasons


def _linked_values(
    refs: Sequence[str],
    index: Mapping[str, ModelT],
    source: str,
    record_id: str,
    field_prefix: str,
    kind: str,
    issues: list[CompilationIssue],
) -> list[tuple[int, ModelT]]:
    linked: list[tuple[int, ModelT]] = []
    for position, ref in enumerate(refs):
        value = _require_ref(
            ref,
            index,
            source,
            record_id,
            f"{field_prefix}.{position}",
            kind,
            issues,
        )
        if value is not None:
            linked.append((position, value))
    return linked


def _require_ref(
    ref: str,
    index: Mapping[str, ModelT],
    source: str,
    record_id: str,
    field: str,
    kind: str,
    issues: list[CompilationIssue],
) -> ModelT | None:
    value = index.get(ref)
    if value is None:
        issues.append(
            CompilationIssue(
                code="dangling_reference",
                source=source,
                record_id=record_id,
                field=field,
                message=f"unknown {kind} id: {ref}",
            )
        )
    return value
