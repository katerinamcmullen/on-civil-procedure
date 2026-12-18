from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import Registry, confirm_rule


@pytest.mark.parametrize(
    ("rule_number", "proposition_id", "qualifier"),
    (
        (
            "7.08",
            "proposition.disability-settlement-or-consent-judgment-requires-judge-approval",
            "except for a settlement respecting the appointment",
        ),
        (
            "9.01",
            "proposition.estate-or-trust-representative-may-proceed-without-joining-beneficiaries",
            "except in a proceeding to establish or contest will validity",
        ),
        (
            "14.06",
            "proposition.action-and-application-titles-use-stated-role-labels-and-application-authority",
            "outside proceedings under rule 74, 74.1, or 75",
        ),
        (
            "37.13",
            "proposition.judge-may-convert-motion-to-judgment-or-direct-trial-of-issue",
            "except on a motion under rule 74, 74.1, or 75",
        ),
        (
            "38.07",
            "proposition.served-application-respondent-forthwith-delivers-prescribed-appearance-notice",
            "except on an application to pass accounts under rule 74",
        ),
        (
            "38.10",
            "proposition.judge-may-direct-whole-application-or-issue-to-trial",
            "except on an application under rule 74 other than rule 74.18",
        ),
        (
            "39.03",
            "proposition.pending-motion-application-witness-may-be-examined-for-hearing-transcript",
            "except on an application under subsection 140 (3)",
        ),
        (
            "39.03",
            "proposition.rule-39-03-witness-questioning-sequence-includes-cross-and-reexamination",
            "except on an application under subsection 140 (3)",
        ),
        (
            "57.05",
            "proposition.recovery-within-small-claims-limit-may-eliminate-costs",
            "unless the action was transferred to the superior court",
        ),
        (
            "68.07",
            "proposition.divisional-judicial-review-faces-dismissal-at-later-five-year-or-2021-threshold",
            "unless the applicant is under a disability",
        ),
        (
            "72.03",
            "proposition.consent-payment-out-requires-all-party-consent-and-no-relevant-disability",
            "unless the order paying money into court requires a further payment-out order",
        ),
        (
            "76.12.1",
            "proposition.simplified-procedure-caps-costs-at-fifty-thousand-and-disbursements-at-twenty-five-thousand-excluding-hst",
            "commenced on or after january 1, 2020",
        ),
    ),
)
def test_confirm_rule_preserves_material_qualifiers(
    ontario_registry: Path,
    rule_number: str,
    proposition_id: str,
    qualifier: str,
) -> None:
    with Registry.open(ontario_registry) as registry:
        groups = confirm_rule(registry, rule_number).propositions

    propositions = (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )
    proposition = next(
        item for item in propositions if item.proposition_id == proposition_id
    )
    assert qualifier in proposition.statement.casefold()
