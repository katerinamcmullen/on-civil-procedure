from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from agent_checks.criminal_question_corpus import load_criminal_question_corpus
from ontario_civil_procedure import (
    Registry,
    RegistryQueryError,
    build_profile,
    compile_profile,
    confirm_rule,
    explore_issue,
    get_authority,
    search_palace,
)
from ontario_civil_procedure.model import AuthorityKind

PROFILE = (
    Path(__file__).parents[1]
    / "data"
    / "profiles"
    / "ontario-criminal-procedure-v1.yaml"
)


@pytest.fixture(scope="module")
def criminal_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Registry]:
    output = tmp_path_factory.mktemp("criminal-release") / "registry"
    artifacts = build_profile(PROFILE, output)
    with Registry.open(artifacts.directory) as registry:
        yield registry


def test_criminal_profile_compiles_reviewed_rules_and_separate_commentary() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}
    ocj_rules = authorities["authority.ocj-criminal-rules"]
    ocj_commentary = authorities["authority.ocj-criminal-rules-commentary"]
    scj_rules = authorities["authority.scj-criminal-rules"]
    scj_guidance = authorities["authority.scj-criminal-rules-guidance"]
    coa_rules = authorities["authority.coa-criminal-appeal-rules"]
    federal_authorities = {
        authority_id: authorities[authority_id]
        for authority_id in (
            "authority.criminal-code",
            "authority.youth-criminal-justice-act",
            "authority.canada-evidence-act",
            "authority.controlled-drugs-and-substances-act",
        )
    }
    courts_of_justice_act = authorities["authority.courts-of-justice-act"]
    form_authorities = {
        authority_id: authorities[authority_id]
        for authority_id in (
            "authority.ocj-criminal-operational-form-content",
            "authority.ontario-ocj-criminal-form-content",
            "authority.ontario-scj-criminal-form-content",
            "authority.ontario-scj-criminal-jpt-form-content",
            "authority.ontario-coa-criminal-appeal-form-content",
            "authority.ontario-coa-criminal-practice-form-content",
            "authority.ontario-juries-form-content",
            "authority.ontario-scj-publication-ban-form-content",
            "authority.ontario-superior-court-document-content",
            "authority.ocj-toronto-first-appearance-checklist-content",
            "authority.ocj-oshawa-first-appearance-checklist-content",
        )
    }
    current_practice_authorities = {
        "authority.scj-criminal-practice-direction",
        "authority.ocj-criminal-serving-filing",
        "authority.ocj-criminal-mode-appearance",
        "authority.ocj-remote-appearance-code",
        "authority.ocj-public-access-electronic-devices",
        "authority.ocj-pronouns-notice",
        "authority.ocj-media-proceeding-access",
        "authority.ocj-media-recording-access",
        "authority.joint-courts-designated-media",
        "authority.ocj-digital-recording-policy",
        "authority.ontario-criminal-court-file-access",
        "authority.ontario-criminal-exhibit-access",
        "authority.ontario-criminal-record-access-fees",
        "authority.scj-electronic-devices",
        "authority.scj-digital-recordings-transcripts",
        "authority.scj-virtual-courtroom-etiquette",
        "authority.ocj-bail-hearing-direction",
        "authority.ocj-expanded-surety-protocol",
        "authority.ocj-consent-variation-procedures",
        "authority.ocj-criminal-case-management",
        "authority.ocj-jordan-trial-scheduling",
        "authority.ocj-twelve-week-adjournment",
        "authority.ocj-custody-appearance-waiver",
        "authority.ocj-intensive-case-management",
        "authority.ocj-judicial-pretrial-best-practices",
        "authority.ocj-trial-scheduling-procedure",
        "authority.ocj-trial-dates-direction",
        "authority.ocj-section-11b-direction",
        "authority.ocj-private-prosecution-guide",
        "authority.ocj-peace-bond-guide",
        "authority.scj-central-east-criminal-direction",
        "authority.scj-central-south-criminal-direction",
        "authority.scj-central-west-criminal-direction",
        "authority.scj-east-criminal-direction",
        "authority.scj-northeast-criminal-direction",
        "authority.scj-northwest-criminal-direction",
        "authority.scj-southwest-criminal-direction",
        "authority.scj-toronto-criminal-direction",
        "authority.ocj-bail-waiver-bring-forward",
        "authority.ocj-toronto-self-represented-court",
        "authority.ocj-north-bay-streamlined-case-management",
        "authority.ocj-written-consent-release-pilot",
        "authority.ocj-windsor-streamlined-case-management",
        "authority.ocj-oshawa-streamlined-case-management",
        "authority.ocj-toronto-integrated-domestic-violence-court",
        "authority.ocj-thunder-bay-written-consent-release-process",
        "authority.ocj-brantford-written-consent-release-process",
        "authority.coa-criminal-appeal-practice-direction",
        "authority.coa-general-practice-direction",
        "authority.coa-electronic-material-naming-conventions",
        "authority.coa-criminal-lower-court-records-direction",
    }

    assert release.manifest.release_id == "release.ontario-criminal-procedure-v1"
    assert ocj_rules.authority_kind is AuthorityKind.RULES
    assert ocj_rules.currency_date is not None
    assert len(ocj_rules.provisions) == 164
    assert ocj_commentary.authority_kind is AuthorityKind.COURT_GUIDANCE
    assert len(ocj_commentary.provisions) == 21
    electronic_signatures = next(
        item
        for item in ocj_commentary.provisions
        if item.pinpoint == "Commentary on rule 3.4 (2)"
    )
    assert "typing their name into the signature block" in (
        electronic_signatures.text or ""
    )
    assert "Enhanced Designations through their counsel" not in (
        electronic_signatures.text or ""
    )
    assert scj_rules.authority_kind is AuthorityKind.RULES
    assert len(scj_rules.provisions) == 1393
    assert scj_guidance.authority_kind is AuthorityKind.COURT_GUIDANCE
    assert len(scj_guidance.provisions) == 11
    assert coa_rules.authority_kind is AuthorityKind.RULES
    assert len(coa_rules.provisions) == 1174
    assert {
        authority_id: len(authority.provisions)
        for authority_id, authority in federal_authorities.items()
    } == {
            "authority.criminal-code": 11855,
            "authority.youth-criminal-justice-act": 1417,
            "authority.canada-evidence-act": 592,
            "authority.controlled-drugs-and-substances-act": 611,
    }
    assert all(
        authority.currency_date.isoformat() == "2026-06-21"
        for authority in federal_authorities.values()
        if authority.currency_date is not None
    )
    assert courts_of_justice_act.authority_kind is AuthorityKind.STATUTE
    assert courts_of_justice_act.currency_date is not None
    assert len(release.forms) == 96
    assert all(
        authority.authority_kind is AuthorityKind.COURT_FORM_INSTRUCTIONS
        for authority in form_authorities.values()
    )
    assert all(
        authority.authority_kind is not AuthorityKind.JUDICIAL_DECISION
        for authority in release.authorities
    )
    assert current_practice_authorities <= authorities.keys()
    assert all(
        "Enhanced Designation" not in (provision.text or "")
        for authority in release.authorities
        for provision in authority.provisions
    )


def test_criminal_profile_excludes_civil_fee_and_enforcement_records() -> None:
    release = compile_profile(PROFILE)
    authority_ids = {authority.authority_id for authority in release.authorities}

    assert {
        "authority.administration-of-justice-act",
        "authority.courts-of-justice-act",
        "authority.juries-act",
        "authority.oreg-158-03-recordings-and-transcripts",
        "authority.oreg-94-14-court-transcript-fees",
        "authority.rro-1990-reg-4-juror-witness-fees",
        "authority.rro-1990-reg-11-kilometre-allowances",
    } <= authority_ids
    assert {
        "authority.ontario-fee-waiver-form-content",
        "authority.oreg-2-05-fee-waiver",
        "authority.oreg-294-92-sheriffs-fees",
        "authority.oreg-332-16-small-claims-fees",
        "authority.oreg-43-05-estates-mediator-fees",
        "authority.oreg-451-98-civil-mediator-fees",
    }.isdisjoint(authority_ids)
    assert all("fee-waiver" not in form.form_id for form in release.forms)


@pytest.mark.parametrize(
    ("question", "authority_id", "pinpoint", "required_text"),
    (
        (
            "What does Criminal Code section 515 say about the order of release?",
            "authority.criminal-code",
            "section 515 (2.01)",
            "least onerous form of release",
        ),
        (
            "What does Youth Criminal Justice Act section 29 require for detention in custody before sentencing?",
            "authority.youth-criminal-justice-act",
            "section 29 (2)",
            "Justification for detention in custody",
        ),
        (
            "What does Canada Evidence Act section 4 say about a spouse as a witness?",
            "authority.canada-evidence-act",
            "section 4 (2)",
            "married to the accused",
        ),
        (
            "What report does Controlled Drugs and Substances Act section 12.1 require after a seizure?",
            "authority.controlled-drugs-and-substances-act",
            "section 12.1, paragraph (c)",
            "cause a copy of the report to be filed",
        ),
        (
            "What is the Warrant To Search in Criminal Code Form 5?",
            "authority.criminal-code",
            "Form 5",
            "reasonable grounds for believing",
        ),
    ),
)
def test_federal_criminal_questions_recover_exact_current_provisions(
    criminal_registry: Registry,
    question: str,
    authority_id: str,
    pinpoint: str,
    required_text: str,
) -> None:
    result = search_palace(criminal_registry, question, limit=5)
    matching = tuple(
        hit.provision
        for hit in result.source_hits
        if hit.provision.authority_id == authority_id
        and hit.provision.pinpoint == pinpoint
    )

    assert matching
    assert required_text in ((matching[0].heading or "") + (matching[0].text or ""))


def test_criminal_profile_exposes_the_courts_of_justice_act(
    criminal_registry: Registry,
) -> None:
    result = get_authority(
        criminal_registry,
        "authority.courts-of-justice-act",
        provision_ids=("provision.courts-of-justice-act-136.subsection-1",),
    )

    assert result.authority.authority_kind is AuthorityKind.STATUTE
    assert [provision.pinpoint for provision in result.provisions] == [
        "section 136 (1)"
    ]
    assert "no person shall" in (result.provisions[0].text or "")


@pytest.mark.parametrize(
    ("question", "authority_id", "required_text"),
    (
        (
            "What information and terms are on the SCJ media subscriber request form for publication ban notifications?",
            "authority.ontario-scj-publication-ban-form-content",
            "sole purpose of deciding whether or not you wish to attend",
        ),
        (
            "At a first OCJ appearance in Toronto, where does the checklist say to apply for disclosure and find duty counsel?",
            "authority.ocj-toronto-first-appearance-checklist-content",
            "Room 2-100 beside courtroom 201",
        ),
        (
            "At an Oshawa first appearance, where does the checklist send me for fingerprinting, disclosure, and court?",
            "authority.ocj-oshawa-first-appearance-checklist-content",
            "Go to Room #1163 for FINGERPRINTING",
        ),
    ),
)
def test_current_operational_forms_expose_their_exact_source_text(
    criminal_registry: Registry,
    question: str,
    authority_id: str,
    required_text: str,
) -> None:
    result = search_palace(criminal_registry, question, limit=5)
    text = "\n".join(
        hit.provision.text or ""
        for hit in result.source_hits
        if hit.provision.authority_id == authority_id
    )

    assert required_text in text


def test_criminal_search_recovers_shared_jury_and_participant_forms(
    criminal_registry: Registry,
) -> None:
    participant = search_palace(
        criminal_registry,
        (
            "In an SCJ criminal hearing, may each party prepare their own "
            "Participant Information form?"
        ),
        limit=5,
    )
    summons = search_palace(
        criminal_registry,
        "What official form summons a person for Ontario jury service?",
        limit=5,
    )

    assert any(
        hit.provision.authority_id
        == "authority.ontario-superior-court-document-content"
        and "each party may prepare their own form" in (hit.provision.text or "")
        for hit in participant.source_hits
    )
    assert any(
        hit.provision.authority_id == "authority.ontario-juries-form-content"
        and hit.provision.pinpoint.startswith("Form 4 — Summons")
        for hit in summons.source_hits
    )
    release = compile_profile(PROFILE)
    participant_form = next(
        form for form in release.forms
        if form.title == "Participant Information"
    )
    participant_authority = next(
        authority for authority in release.authorities
        if authority.authority_id
        == "authority.ontario-superior-court-document-content"
    )

    assert participant_form.form_number == "Unnumbered"
    assert any(
        provision.pinpoint
        == "Participant Information — version 2021-12-16"
        for provision in participant_authority.provisions
    )
    assert any(
        provision.pinpoint == "Participant Information, extracted text part 1"
        for provision in participant_authority.provisions
    )


def test_criminal_search_recovers_publication_ban_notice_and_direction(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        (
            "For an SCJ criminal request for a discretionary publication ban, "
            "what notice goes to the media and what official form is used?"
        ),
        limit=5,
    )

    assert any(
        hit.provision.authority_id == "authority.scj-criminal-practice-direction"
        and "must provide notice to the media" in (hit.provision.text or "")
        for hit in result.source_hits
    )
    assert any(
        hit.provision.authority_id
        == "authority.ontario-scj-publication-ban-form-content"
        and hit.provision.heading == "Notice of Request for Publication Ban"
        for hit in result.source_hits
    )


def test_ocj_rules_resolve_deep_subdivisions_and_definitions(
    criminal_registry: Registry,
) -> None:
    nested = confirm_rule(
        criminal_registry,
        "OCJ criminal rule 1.1 (2) (d) (i)",
    )
    definition = confirm_rule(
        criminal_registry,
        "OCJ criminal rule 1.3, definition “Court”",
    )

    assert nested.provision is not None
    assert nested.provision.pinpoint == "rule 1.1 (2) (d) (i)"
    assert "gravity of the alleged offence" in (nested.provision.text or "")
    assert definition.provision is not None
    assert "justice of the peace" in (definition.provision.text or "")


def test_ocj_service_question_recovers_current_html_wording(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        (
            "How far before the hearing must an OCJ Form 1 application be served and "
            "filed with proof of service?"
        ),
        limit=5,
    )

    provisions = (
        *(item for source in result.grounded_sources for item in source.provisions),
        *(hit.provision for hit in result.source_hits),
    )
    assert any(
        provision.pinpoint == "rule 3.1 (1)"
        and "with proof of service at least 30 days" in (provision.text or "")
        for provision in provisions
    )


def test_ocj_commentary_is_searchable_but_not_mixed_into_rule_text(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        "Do I need to reproduce well known material with my criminal application?",
        limit=5,
    )
    rule = confirm_rule(criminal_registry, "OCJ criminal rule 2.3 (2)")

    assert any(
        hit.provision.authority_id == "authority.ocj-criminal-rules-commentary"
        and "There is no need to reproduce well known material"
        in (hit.provision.text or "")
        for hit in result.source_hits
    )
    assert rule.provision is not None
    assert "well known material" not in (rule.provision.text or "")


def test_scj_rules_resolve_lettered_rules_and_definition_children(
    criminal_registry: Registry,
) -> None:
    waiver = confirm_rule(
        criminal_registry,
        "SCJ criminal rule 29a.05 (1) (b)",
    )
    holiday = confirm_rule(
        criminal_registry,
        "Superior Court of Justice criminal rule 1.03, definition “holiday” (i)",
    )
    certificate = confirm_rule(
        criminal_registry,
        "SCJ criminal rule 5.08 (5) (b)",
    )

    assert waiver.authority.authority_id == "authority.scj-criminal-rules"
    assert waiver.provision is not None
    assert waiver.provision.pinpoint == "rule 29A.05 (1) (b)"
    assert "designate of the Regional Senior Judge" in (waiver.provision.text or "")
    assert holiday.provision is not None
    assert holiday.provision.pinpoint == ("rule 1.03, definition “holiday” (i)")
    assert "any Saturday or Sunday" in (holiday.provision.text or "")
    assert certificate.provision is not None
    assert (certificate.provision.parent_provision_id or "").endswith(".subrule-5")
    assert "acceptance of service" in (certificate.provision.text or "")


def test_criminal_appeal_rules_resolve_definitions_and_complete_subtrees(
    criminal_registry: Registry,
) -> None:
    holiday = confirm_rule(
        criminal_registry,
        "Ontario criminal appeal rule 2 (1), definition “holiday” (a)",
    )
    perfection = confirm_rule(
        criminal_registry,
        "Court of Appeal criminal rule 44 (5)",
    )

    assert holiday.authority.authority_id == "authority.coa-criminal-appeal-rules"
    assert holiday.provision is not None
    assert holiday.provision.pinpoint == ("rule 2 (1), definition “holiday” (a)")
    assert "Any Saturday or Sunday" in (holiday.provision.text or "")
    assert perfection.provision is not None
    assert "or such other period as is directed" in (perfection.provision.text or "")


def test_current_appeal_directions_override_rules_and_recover_filing_effects(
    criminal_registry: Registry,
) -> None:
    hearing = search_palace(
        criminal_registry,
        "Does criminal appeal Rule 10 or Form 6 still govern the manner of hearing?",
        limit=5,
    )
    filing = search_palace(
        criminal_registry,
        "Which Court of Appeal filing-stamp date controls a deadline?",
        limit=5,
    )
    text = "\n".join(
        provision.text or ""
        for result in (hearing, filing)
        for source in result.grounded_sources
        for provision in source.provisions
    ) + "\n".join(
        hit.provision.text or ""
        for result in (hearing, filing)
        for hit in result.source_hits
    )
    sealed_exhibits = get_authority(
        criminal_registry,
        "authority.coa-criminal-lower-court-records-direction",
        query="sealed court documents and sealed exhibits",
    )

    assert "rule 10" in text
    assert "do not apply unless otherwise ordered" in text
    assert "SUBMITTED" in text
    assert "FILED" in text
    assert any(
        "shall not send" in (item.text or "")
        and "unless so ordered" in (item.text or "")
        for item in sealed_exhibits.provisions
    )


def test_coa_numbered_guidance_keeps_nested_steps_with_their_paragraph(
    criminal_registry: Registry,
) -> None:
    result = get_authority(
        criminal_registry,
        "authority.coa-general-practice-direction",
        provision_ids=("provision.coa-general-practice-direction.paragraph-140",),
    )

    assert len(result.provisions) == 1
    paragraph = result.provisions[0]
    assert paragraph.pinpoint == "140"
    assert "requesting a case management conference" in (paragraph.text or "")
    assert "Determine the content of the materials" in (paragraph.text or "")
    assert "Set the schedule for the serving and filing" in (paragraph.text or "")


def test_ocj_bail_paragraphs_keep_lists_without_absorbing_page_furniture(
    criminal_registry: Registry,
) -> None:
    result = get_authority(
        criminal_registry,
        "authority.ocj-bail-hearing-direction",
        provision_ids=(
            "provision.ocj-bail-hearing-direction.paragraph-3-1",
            "provision.ocj-bail-hearing-direction.paragraph-6-1",
            "provision.ocj-bail-hearing-direction.paragraph-6-2",
        ),
    )
    paragraphs = {item.pinpoint: item.text or "" for item in result.provisions}

    assert "The Crown position on detention" in paragraphs["3.1"]
    assert "Two or more proposed sureties" in paragraphs["6.1"]
    assert "Specialized prosecution team matters" in paragraphs["6.1"]
    assert "Sharon Nicklas" not in paragraphs["6.2"]
    assert "This includes synopses" not in paragraphs["6.2"]


def test_regional_protocol_paragraphs_keep_nested_scope_without_footers(
    criminal_registry: Registry,
) -> None:
    north_bay = get_authority(
        criminal_registry,
        "authority.ocj-north-bay-streamlined-case-management",
        provision_ids=(
            "provision.ocj-north-bay-streamlined-case-management.paragraph-1-3",
            "provision.ocj-north-bay-streamlined-case-management.paragraph-3-11",
        ),
    )
    oshawa = get_authority(
        criminal_registry,
        "authority.ocj-oshawa-streamlined-case-management",
        provision_ids=(
            "provision.ocj-oshawa-streamlined-case-management.paragraph-1-3",
            "provision.ocj-oshawa-streamlined-case-management.paragraph-4-17",
        ),
    )
    north_bay_paragraphs = {
        item.pinpoint: item.text or "" for item in north_bay.provisions
    }
    oshawa_paragraphs = {item.pinpoint: item.text or "" for item in oshawa.provisions}

    assert "Any accused person held for a bail hearing" in north_bay_paragraphs["1.3"]
    assert "Any accused persons with Federal (drug) charges" in (
        oshawa_paragraphs["1.3"]
    )
    assert "Useful resources" not in north_bay_paragraphs["3.11"]
    assert "Summary Legal Advice" not in oshawa_paragraphs["4.17"]


def test_qualified_rule_fallback_stays_within_rule_and_court(
    criminal_registry: Registry,
) -> None:
    root = confirm_rule(
        criminal_registry,
        "SCJ criminal rule 8.01 direct communication",
    )
    definition = confirm_rule(
        criminal_registry,
        "SCJ criminal rule 1.03 holiday definition",
    )

    assert root.provision is not None
    assert root.provision.pinpoint == "rule 8.01"
    assert definition.provision is not None
    assert definition.provision.pinpoint.startswith("rule 1.03, definition “holiday”")

    scoped = confirm_rule(
        criminal_registry,
        "OCJ criminal rule 1.3 service file",
    )

    assert scoped.authority.authority_id == "authority.ocj-criminal-rules"
    assert scoped.provision is not None
    assert scoped.provision.pinpoint.startswith("rule 1.3")


def test_scj_schedule_protocol_is_retrievable_without_case_authorities(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        (
            "What may the assigned judge do about privilege and production of trial "
            "counsel's file on an incompetence appeal?"
        ),
        limit=5,
    )

    assert any(
        hit.provision.authority_id == "authority.scj-criminal-rules-guidance"
        and hit.provision.pinpoint == "Schedule 1, paragraph 10"
        and "claims of privilege" in (hit.provision.text or "")
        for hit in result.source_hits
    )


def test_criminal_guidance_preserves_recursive_in_body_paragraphs() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}
    mode = authorities["authority.scj-criminal-practice-direction"]
    mode_by_id = {item.provision_id: item for item in mode.provisions}
    naming = next(
        item
        for item in mode.provisions
        if "B. Standard document naming protocol" in item.pinpoint
        and item.pinpoint.endswith("— (i)")
    )
    bail = next(
        item
        for item in mode.provisions
        if item.pinpoint.endswith("— (ii)")
        and "C. Presumptive guidelines" in item.pinpoint
    )
    bail_hearing = next(
        item
        for item in mode.provisions
        if item.pinpoint.endswith("— (ii) — (a)")
    )
    bail_review = next(
        item
        for item in mode.provisions
        if item.pinpoint.endswith("— (ii) — (b)")
    )
    bail_variation = next(
        item
        for item in mode.provisions
        if "Part V: Bail Variations" in item.pinpoint
        and item.pinpoint.endswith("— (d)")
    )
    bail_variation_child = next(
        item
        for item in mode.provisions
        if "Part V: Bail Variations" in item.pinpoint
        and item.pinpoint.endswith("— (d) — (ii)")
    )

    assert naming.parent_provision_id is not None
    assert mode_by_id[naming.parent_provision_id].pinpoint.endswith(
        "B. Standard document naming protocol"
    )
    assert bail.parent_provision_id is not None
    assert mode_by_id[bail.parent_provision_id].pinpoint.endswith(
        "C. Presumptive guidelines to determine mode of proceeding in criminal matters"
    )
    assert bail_hearing.parent_provision_id == bail.provision_id
    assert bail_review.parent_provision_id == bail.provision_id
    assert "All bail hearings will be held virtually" in (bail_hearing.text or "")
    assert "All bail reviews and 90-day detention reviews" in (bail_review.text or "")
    assert bail_variation_child.parent_provision_id == bail_variation.provision_id

    toronto = authorities["authority.scj-toronto-criminal-direction"]
    toronto_by_id = {item.provision_id: item for item in toronto.provisions}
    remote_hearings = next(
        item
        for item in toronto.provisions
        if "A.5 Other matters" in item.pinpoint
        and item.pinpoint.endswith("— (ii)")
    )
    trial_dates = next(
        item
        for item in toronto.provisions
        if "A.5 Other matters" in item.pinpoint
        and item.pinpoint.endswith("— (ii) — (e)")
    )
    assert trial_dates.parent_provision_id == remote_hearings.provision_id
    assert "trial confirmation form" in (trial_dates.text or "")
    assert toronto_by_id[trial_dates.parent_provision_id].pinpoint.endswith("— (ii)")

    consent = authorities["authority.ocj-written-consent-release-pilot"]
    consent_by_id = {item.provision_id: item for item in consent.provisions}
    consent_step = next(
        item for item in consent.provisions if item.pinpoint == "2.2"
    )
    accused_confirmation = next(
        item for item in consent.provisions if item.pinpoint == "2.2 — (ii)"
    )
    assert accused_confirmation.parent_provision_id == consent_step.provision_id
    assert consent_by_id[accused_confirmation.parent_provision_id].pinpoint == "2.2"

    appendix = authorities["authority.coa-electronic-material-naming-conventions"]
    root = next(item for item in appendix.provisions if item.parent_provision_id is None)
    paragraphs = {
        item.pinpoint.rsplit(" — ", 1)[-1]: item
        for item in appendix.provisions
        if item.parent_provision_id == root.provision_id
    }
    assert set(paragraphs) == {"1", "2", "3"}
    assert "volume number should be placed" in (paragraphs["2"].text or "")


def test_current_ocj_practice_directions_recover_operational_details(
    criminal_registry: Registry,
) -> None:
    filing = search_palace(
        criminal_registry,
        ("In OCJ criminal court, what must the email filing subject line include?"),
        limit=5,
    )
    bail = search_palace(
        criminal_registry,
        "What is the target duration of a routine contested OCJ bail hearing?",
        limit=5,
    )
    surety = search_palace(
        criminal_registry,
        (
            "Is the expanded surety declaration mandatory, and can it be used "
            "at every Ontario bail court?"
        ),
        limit=5,
    )
    case_management = search_palace(
        criminal_registry,
        (
            "How many case management court appearances may an out-of-custody "
            "adult criminal matter have?"
        ),
        limit=5,
    )

    assert any(
        hit.provision.authority_id == "authority.ocj-criminal-serving-filing"
        and "ACCUSED PERSON’S NAME" in (hit.provision.text or "")
        for hit in filing.source_hits
    )
    assert any(
        hit.provision.authority_id == "authority.ocj-bail-hearing-direction"
        and "no longer than 30 minutes" in (hit.provision.text or "")
        for hit in bail.source_hits
    )
    surety_text = "\n".join(
        hit.provision.text or ""
        for hit in surety.source_hits
        if hit.provision.authority_id == "authority.ocj-expanded-surety-protocol"
    )
    assert "all locations province wide" in surety_text
    assert "not a mandatory form in any location" in surety_text
    assert any(
        hit.provision.authority_id == "authority.ocj-jordan-trial-scheduling"
        and "no more than 3 appearances" in (hit.provision.text or "")
        for hit in case_management.source_hits
    )


def test_joint_courts_designated_media_directory_is_navigable(
    criminal_registry: Registry,
) -> None:
    result = get_authority(
        criminal_registry,
        "authority.joint-courts-designated-media",
    )
    provisions = {item.pinpoint: item.text or "" for item in result.provisions}

    assert "Bloomberg" in provisions["News Agencies — Overview"]
    assert provisions["Radio — Public Networks"] == "CBC/Radio-Canada"
    assert "Canadian Broadcasting Corporation" in provisions[
        "Television — Networks/Specialty Channels"
    ]
    assert "application for an order authorizing access" in provisions[
        "Joint Courts' List of Designated Media for Access to Digital Court "
        "Recordings — Overview"
    ]


def test_scj_provincial_criminal_direction_is_searchable(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        (
            "What must counsel do after changing a position taken on the SCJ "
            "criminal pre-trial conference form?"
        ),
        limit=5,
    )

    assert any(
        hit.provision.authority_id == "authority.scj-criminal-practice-direction"
        and "provide written notice" in (hit.provision.text or "")
        and "further judicial pre-trial conference" in (hit.provision.text or "")
        for hit in result.source_hits
    )


def test_ocj_digital_recording_policy_recovers_access_distinctions(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        (
            "Does a member of the public need a court order to obtain an OCJ "
            "digital audio recording?"
        ),
        limit=5,
    )

    policy_text = "\n".join(
        hit.provision.text or ""
        for hit in result.source_hits
        if hit.provision.authority_id == "authority.ocj-digital-recording-policy"
    )
    assert "with a court order" in policy_text
    assert "Members of the public" in policy_text


@pytest.mark.parametrize(
    ("question", "authority_id", "required_text"),
    (
        (
            "Can defence counsel make an audio recording of an OCJ court proceeding for note-taking?",
            "authority.ocj-public-access-electronic-devices",
            ("note-taking purposes only", "must be advised"),
        ),
        (
            "What approval and restrictions apply if defence counsel wants to make an audio recording of an SCJ proceeding for note-taking?",
            "authority.scj-electronic-devices",
            (
                "must request the presiding judge’s approval",
                "sole purpose of note-taking",
            ),
        ),
        (
            "Can the public access a criminal pre-enquête file if no process was issued?",
            "authority.ontario-criminal-court-file-access",
            ("If process is not issued", "not publicly accessible"),
        ),
    ),
)
def test_courtroom_and_record_access_questions_recover_the_governing_policy(
    criminal_registry: Registry,
    question: str,
    authority_id: str,
    required_text: tuple[str, ...],
) -> None:
    result = search_palace(criminal_registry, question, limit=5)
    source_text = "\n".join(
        hit.provision.text or ""
        for hit in result.source_hits
        if hit.provision.authority_id == authority_id
    )

    assert all(text in source_text for text in required_text)


@pytest.mark.parametrize(
    ("question", "authority_id", "required_text"),
    (
        (
            "Where do I email an SCJ criminal filing in Brampton or Milton?",
            "authority.scj-central-west-criminal-direction",
            ("BramptonSCJcrimadmin@ontario.ca", "milton.scj.criminal@ontario.ca"),
        ),
        (
            "In the Central West Region, is a summary conviction appeal in person or virtual?",
            "authority.scj-central-west-criminal-direction",
            ("In-person | Virtual | In-writing", "Summary Conviction Appeal | x"),
        ),
        (
            "How long can a bail appearance waiver adjournment be, and how many consecutive appearances may be waived?",
            "authority.ocj-bail-waiver-bring-forward",
            ("seven (7) business days", "four consecutive appearances"),
        ),
        (
            "Can the written consent release pilot be used between court dates without bringing the matter forward?",
            "authority.ocj-written-consent-release-pilot",
            ("scheduled on a future date", "does not need to request"),
        ),
    ),
)
def test_location_specific_questions_recover_current_procedure(
    criminal_registry: Registry,
    question: str,
    authority_id: str,
    required_text: tuple[str, ...],
) -> None:
    result = search_palace(criminal_registry, question, limit=5)
    source_text = "\n".join(
        hit.provision.text or ""
        for hit in result.source_hits
        if hit.provision.authority_id == authority_id
    )

    assert all(text in source_text for text in required_text)


def test_central_west_criminal_sections_exclude_other_case_types(
    criminal_registry: Registry,
) -> None:
    authority = get_authority(
        criminal_registry,
        "authority.scj-central-west-criminal-direction",
    )
    text = "\n".join(item.text or "" for item in authority.provisions)

    assert "BramptonSCJcrimadmin@ontario.ca" in text
    assert "Civil Claims Online" not in text
    assert "Family Claims Online" not in text


def test_written_release_search_recovers_both_local_processes(
    criminal_registry: Registry,
) -> None:
    result = search_palace(
        criminal_registry,
        (
            "How do the Thunder Bay and Brantford written consent release pilots "
            "differ for an accused between court dates or a release requiring a surety?"
        ),
        limit=5,
    )
    by_authority = {
        authority_id: "\n".join(
            hit.provision.text or ""
            for hit in result.source_hits
            if hit.provision.authority_id == authority_id
        )
        for authority_id in (
            "authority.ocj-thunder-bay-written-consent-release-process",
            "authority.ocj-brantford-written-consent-release-process",
        )
    }

    assert (
        "primarily address accused persons who are between Court dates"
        in (by_authority["authority.ocj-thunder-bay-written-consent-release-process"])
    )
    assert (
        "between court dates"
        in by_authority["authority.ocj-brantford-written-consent-release-process"]
    )
    assert "Releases that require sureties" in "\n".join(by_authority.values())


def test_criminal_forms_reach_exact_legacy_and_dynamic_source_text(
    criminal_registry: Registry,
) -> None:
    ocj = explore_issue(criminal_registry, "issue.ocj-criminal-forms")
    scj = explore_issue(criminal_registry, "issue.scj-criminal-forms")
    coa = explore_issue(
        criminal_registry,
        "issue.coa-criminal-appeal-forms",
    )
    jpt = get_authority(
        criminal_registry,
        "authority.ontario-scj-criminal-jpt-form-content",
        query="Is Counsel retained?",
    )
    form_19_notes = get_authority(
        criminal_registry,
        "authority.ontario-scj-criminal-form-content",
        query="No notice of application is required",
    )
    inmate_notice = get_authority(
        criminal_registry,
        "authority.ontario-coa-criminal-appeal-form-content",
        query="deliver this notice to the senior official of your institution",
    )
    inmate_addendum = get_authority(
        criminal_registry,
        "authority.ontario-coa-criminal-practice-form-content",
        query="experienced difficulty signing and submitting",
    )

    assert {form.form_number for form in ocj.forms} == {
        "1",
        "2",
        "3",
        "CAO-650.01",
    }
    assert all(
        form.language_availability == ("English", "French") for form in ocj.forms
    )
    assert {form.form_number for form in scj.forms} == {
        "1",
        "2",
        "2A",
        "2B",
        "2C",
        "2D",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "10A",
        "10B",
        "11",
        "12",
        "13",
        "13A",
        "14",
        "15",
        "16",
        "17 & 18A1",
        "18",
        "18C.1",
        "18C.2",
        "19",
        "20",
        "21",
        "22",
        "23",
        "Media subscriber request",
        "Unnumbered",
    }
    assert {form.form_number for form in coa.forms} == {
        *(str(number) for number in range(1, 22) if number != 16),
        "16a",
        "16b",
        "Schedule A",
        "Counsel slip",
        "Inmate appeal addendum",
        "Inmate abandonment addendum",
    }
    assert all(form.language_availability == ("English",) for form in coa.forms)
    assert any(
        "WITHIN 30 DAYS OF THE DATE YOU WERE SENTENCED" in (item.text or "")
        for item in inmate_notice.provisions
    )
    assert any(
        "experienced difficulty signing" in (item.text or "")
        for item in inmate_addendum.provisions
    )
    assert any("Is Counsel retained?" in (item.text or "") for item in jpt.provisions)
    assert all("dummy text" not in (item.text or "") for item in jpt.provisions)
    assert any(
        "No notice of application is required" in (item.text or "")
        for item in form_19_notes.provisions
    )


def test_ocj_operational_forms_expose_current_sources_and_variants(
    criminal_registry: Registry,
) -> None:
    room = explore_issue(
        criminal_registry,
        "issue.ocj-criminal-operational-forms",
    )
    release_form_text = get_authority(
        criminal_registry,
        "authority.ocj-criminal-operational-form-content",
        query="Version July 2026 proposed consent release",
    )
    forms = {form.form_id: form for form in room.forms}

    assert set(forms) == {
        "form.ocj-criminal-operational-consent-bail-variation",
        "form.ocj-criminal-operational-consent-police-undertaking-variation",
        "form.ocj-criminal-operational-custody-appearance-waiver",
        "form.ocj-criminal-operational-digital-recording-counsel",
        "form.ocj-criminal-operational-digital-recording-public",
        "form.ocj-criminal-operational-expanded-surety-declaration",
        "form.ocj-criminal-operational-notice-election",
        "form.ocj-criminal-operational-peace-bond",
        "form.ocj-criminal-operational-private-prosecution",
        "form.ocj-criminal-operational-proposed-consent-release",
        "form.ocj-criminal-operational-special-bail-hearing",
        "form.ocj-criminal-operational-surety-declaration",
        "form.ocj-criminal-operational-trial-scheduling",
        "form.ocj-criminal-operational-virtual-plea",
        (
            "form.catalog-ocj-oshawa-first-appearance-checklist-"
            "oshawa-first-appearance-checklist-undated"
        ),
        (
            "form.catalog-ocj-toronto-first-appearance-checklist-"
            "toronto-first-appearance-checklist-undated"
        ),
    }
    assert all("Enhanced Designation" not in form.title for form in room.forms)

    notice = forms["form.ocj-criminal-operational-notice-election"]
    assert str(notice.official_download_url).endswith("/CAO-536-2-1-rev0919-fil.doc")
    assert not notice.alternate_download_urls

    special_bail = forms["form.ocj-criminal-operational-special-bail-hearing"]
    assert set(special_bail.available_formats) == {"Microsoft Word", "PDF"}
    assert len(special_bail.alternate_download_urls) == 3

    expanded = forms["form.ocj-criminal-operational-expanded-surety-declaration"]
    assert expanded.available_formats == ("Dynamic PDF", "Static PDF")
    assert len(expanded.alternate_download_urls) == 1
    assert "Static%20PDF%20Form" in str(expanded.alternate_download_urls[0])

    written_release = forms["form.ocj-criminal-operational-proposed-consent-release"]
    assert written_release.available_formats == ("PDF",)
    assert written_release.revised_on is None
    assert any(
        "Version July 2026" in (item.text or "")
        for item in release_form_text.provisions
    )


@pytest.mark.parametrize(
    ("question", "authority_id", "required_text"),
    (
        (
            "How do I apply to start a private prosecution in the Ontario Court of Justice?",
            "authority.ocj-private-prosecution-guide",
            ("remote (electronic)", "in person"),
        ),
        (
            "What is the difference between a peace bond under section 810 and one under section 810.03?",
            "authority.ocj-peace-bond-guide",
            ("s. 810.03 peace bond", "s. 810 peace bond"),
        ),
        (
            "What courthouse choices are available on the criminal trial scheduling form?",
            "authority.ocj-criminal-operational-form-content",
            ("Courthouse options", "Barrie", "Ottawa"),
        ),
        (
            "Does the public need a court order for an OCJ digital audio recording, and what undertaking form is used?",
            "authority.ocj-digital-recording-policy",
            ("with a court order", "Members of the public"),
        ),
        (
            "What form applies to a virtual guilty plea on consent in Ontario criminal court?",
            "authority.ocj-criminal-operational-form-content",
            ("VIRTUAL PLEA APPLICATION", "unless the Court allows a virtual plea"),
        ),
    ),
)
def test_operational_questions_recover_reviewed_official_text(
    criminal_registry: Registry,
    question: str,
    authority_id: str,
    required_text: tuple[str, ...],
) -> None:
    result = search_palace(criminal_registry, question, limit=5)
    source_text = "\n".join(
        hit.provision.text or ""
        for hit in result.source_hits
        if hit.provision.authority_id == authority_id
    )

    assert result.hits[0].issue_id == "issue.ocj-criminal-operational-forms"
    assert all(text in source_text for text in required_text)


def test_scj_form_references_disambiguate_foreign_and_compound_labels() -> None:
    release = compile_profile(PROFILE)
    forms = {form.form_number: form for form in release.forms}

    assert {anchor.provision_id for anchor in forms["13"].rule_refs} == {
        "provision.scj-criminal-rules-23.04.subrule-1.clause-f"
    }
    assert {anchor.provision_id for anchor in forms["20"].rule_refs} == {
        "provision.scj-criminal-rules-50.02.subrule-1"
    }
    assert {anchor.provision_id for anchor in forms["18C.1"].rule_refs} == {
        "provision.scj-criminal-rules-28.04.subrule-31"
    }


def test_unqualified_overlapping_rule_number_refuses_ambiguity(
    criminal_registry: Registry,
) -> None:
    with pytest.raises(RegistryQueryError, match="ambiguous"):
        confirm_rule(criminal_registry, "rule 1.03")


def test_criminal_rule_rooms_keep_their_court_context(
    criminal_registry: Registry,
) -> None:
    ocj = explore_issue(criminal_registry, "issue.ocj-criminal-rule-1")
    scj = explore_issue(criminal_registry, "issue.scj-criminal-rule-1")

    assert {group.authority_id for group in ocj.rule_groups} == {
        "authority.ocj-criminal-rules"
    }
    assert {group.authority_id for group in scj.rule_groups} == {
        "authority.scj-criminal-rules"
    }


def test_criminal_questions_open_their_reviewed_records(
    criminal_registry: Registry,
) -> None:
    corpus = load_criminal_question_corpus(compile_profile(PROFILE))

    for question in corpus.questions:
        ids_by_authority: dict[str, list[str]] = {}
        for provision_id in question.required_provision_ids:
            authority_id = criminal_registry.provision(provision_id).authority_id
            ids_by_authority.setdefault(authority_id, []).append(provision_id)
        opened = {
            item.provision_id
            for authority_id, provision_ids in ids_by_authority.items()
            for item in criminal_registry.authority_excerpt(
                authority_id,
                provision_ids=provision_ids,
            ).provisions
        }
        assert opened == set(question.required_provision_ids)


def test_public_criminal_guides_retrieve_semantic_steps(
    criminal_registry: Registry,
) -> None:
    peace_bond = search_palace(
        criminal_registry,
        "What type of peace bond and what is the first step in applying?",
        limit=5,
    )
    private_prosecution = search_palace(
        criminal_registry,
        (
            "How do I start a private prosecution remotely and what happens "
            "if the information is insufficient?"
        ),
        limit=5,
    )

    peace_pinpoints = {
        hit.provision.pinpoint
        for hit in peace_bond.source_hits
        if hit.provision.authority_id == "authority.ocj-peace-bond-guide"
    }
    private_pinpoints = {
        hit.provision.pinpoint
        for hit in private_prosecution.source_hits
        if hit.provision.authority_id == "authority.ocj-private-prosecution-guide"
    }

    assert {
        "What type of Peace Bond?",
        "What is the First Step in Applying for a Peace Bond?",
    } <= peace_pinpoints
    assert {
        "Guide for Applying for a Private Prosecution — English — Overview",
        "What Happens After I Meet with the Justice of the Peace?",
    } <= private_pinpoints
