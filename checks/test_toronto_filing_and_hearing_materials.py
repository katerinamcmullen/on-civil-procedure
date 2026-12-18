from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    IssueExplorationResult,
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
PORTAL_ID = "issue.toronto-ocpp-and-case-center-routing"
FILING_ID = "issue.toronto-civil-electronic-filing-and-fees"
MATERIALS_ID = "issue.toronto-motion-and-application-hearing-materials"
TORONTO_PROVISIONS = {
    "provision.scj-toronto-pd-scope",
    "provision.scj-toronto-pd-2-to-5-portal-and-case-center",
    "provision.scj-toronto-pd-7-to-9-case-center-controls",
    "provision.scj-toronto-pd-11-portal-location-exception",
    "provision.scj-toronto-pd-civil-1-to-7-electronic-filing",
    "provision.scj-toronto-pd-civil-9-to-10-document-naming",
    "provision.scj-toronto-pd-civil-11-to-16-fees",
    "provision.scj-toronto-pd-civil-17-to-20-hearing-materials",
}


def _proposition_ids(result: IssueExplorationResult) -> set[str]:
    groups = result.propositions
    return {
        proposition.proposition_id
        for role in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in role
    }


def _proposition_text(result: IssueExplorationResult) -> str:
    groups = result.propositions
    return " ".join(
        proposition.statement
        for role in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in role
    ).casefold()


def test_toronto_filing_rooms_return_reviewed_regional_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        portal = explore_issue(registry, PORTAL_ID)
        public_portal = explore_issue(
            registry,
            "issue.ontario-courts-public-portal",
        )
        filing = explore_issue(registry, FILING_ID)
        materials = explore_issue(registry, MATERIALS_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=TORONTO_PROVISIONS,
        )

    assert {
        "proposition.toronto-portal-integrates-filing-and-staff-case-center-upload",
        "proposition.toronto-case-center-has-page-bundle-review-and-no-deletion-controls",
        "proposition.toronto-portal-location-limit-has-civil-email-fallbacks",
    } <= _proposition_ids(portal)
    assert {
        "proposition.ontario-guidance-routes-toronto-civil-filings-to-ocpp",
        "proposition.ontario-toronto-online-submission-awaits-review-and-supports-correction",
    } <= _proposition_ids(public_portal)
    assert {
        "proposition.ordinary-civil-statement-of-claim-issuance-fee-is-243-through-2026",
        "proposition.ontario-guidance-routes-toronto-civil-filings-to-ocpp",
        "proposition.ontario-toronto-online-submission-awaits-review-and-supports-correction",
        "proposition.toronto-civil-portal-submission-date-follows-registrar-confirmation",
        "proposition.toronto-civil-sealing-and-access-limits-permit-other-filing-channels",
        "proposition.toronto-email-filer-retains-and-produces-paper-original",
        "proposition.toronto-court-fee-payment-follows-submission-channel",
        "proposition.toronto-fee-waiver-submission-uses-ocpp-waiver-option",
    } <= _proposition_ids(filing)
    filing_text = _proposition_text(filing)
    assert "court-counter services remain available" in filing_text
    assert "request issuance" in filing_text
    assert "ontario courts public portal" in filing_text
    assert "submitted, not yet filed or issued" in filing_text
    assert "corrected and resubmitted" in filing_text
    assert "fee on issuing a statement of claim is $243" in filing_text
    assert "verified only through december 31, 2026" in filing_text
    assert "selects the fee-waiver option" in filing_text
    assert {
        "provision.ontario-civil-online-filing-toronto-route-and-status",
        "provision.ontario-court-fee-waiver-online-route",
        "provision.oreg-293-92-1-1-1-i",
        "provision.oreg-293-92-1-2-1-opening",
        "provision.oreg-293-92-3-1-1-to-2-i",
        "provision.oreg-293-92-6-1",
    } <= {item.provision_id for item in filing.provisions}
    assert {
        "authority.ontario-civil-online-filing-guidance",
        "authority.ontario-court-fee-waiver-guidance",
        "authority.oreg-293-92-superior-court-fees",
        AUTHORITY_ID,
    } == {item.authority_id for item in filing.authorities}
    assert {
        "proposition.toronto-moving-party-distributes-case-center-and-hearing-access",
        "proposition.toronto-motion-costs-outline-is-served-filed-and-three-pages",
        "proposition.toronto-factum-draft-order-and-compendium-use-shared-format-rules",
    } <= _proposition_ids(materials)
    assert {item.provision_id for item in authority.provisions} == TORONTO_PROVISIONS


def test_toronto_portal_route_traverses_into_filing_and_shared_case_center(
    ontario_registry: Path,
) -> None:
    case_center_scope = "issue.case-center-scope-uploads-and-deadlines"
    case_center_format = "issue.case-center-format-compendium-and-file-distinction"
    public_portal = "issue.ontario-courts-public-portal"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, PORTAL_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {
        PORTAL_ID,
        FILING_ID,
        case_center_scope,
        case_center_format,
        public_portal,
    } <= set(rooms)
    assert "provision.rules-4.05.2.1" in rooms[public_portal].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center_scope].provision_ids
    assert (
        "provision.scj-toronto-pd-civil-1-to-7-electronic-filing"
        in rooms[FILING_ID].provision_ids
    )


def test_toronto_filing_and_hearing_material_routes_reuse_rules_palace(
    ontario_registry: Path,
) -> None:
    issuance = "issue.document-issuance-filing-channels-and-place"
    naming = "issue.provincial-electronic-document-naming"
    costs = "issue.costs-materials-and-assessment-directions"
    factum = "issue.factum-argument-citations-and-electronic-format"
    draft_order = "issue.draft-order-preparation-and-content"

    with Registry.open(ontario_registry) as registry:
        filing = explore_issue_journey(registry, FILING_ID, max_depth=1)
        materials = explore_issue_journey(registry, MATERIALS_ID, max_depth=1)

    filing_rooms = {room.issue.issue_id: room for room in filing.rooms}
    material_rooms = {room.issue.issue_id: room for room in materials.rooms}
    assert {FILING_ID, issuance, naming} <= set(filing_rooms)
    assert "provision.rules-4.05" in filing_rooms[issuance].provision_ids
    assert (
        "provision.scj-toronto-pd-civil-9-to-10-document-naming"
        in filing_rooms[naming].provision_ids
    )

    assert {MATERIALS_ID, costs, factum, draft_order} <= set(material_rooms)
    assert "provision.rules-57.01" in material_rooms[costs].provision_ids
    assert "provision.rules-4.06.1" in material_rooms[factum].provision_ids
    assert "provision.rules-59.03" in material_rooms[draft_order].provision_ids
