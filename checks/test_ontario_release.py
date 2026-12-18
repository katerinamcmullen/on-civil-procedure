import hashlib
from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    compile_release,
    explore_issue,
    explore_issue_journey,
    get_authority,
)

ONTARIO_RELEASE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)

OFFICIAL_RULE_ORDER = (
    "1",
    "2",
    "2.1",
    "2.2",
    "3",
    "4",
    "4.1",
    "5",
    "6",
    "6.1",
    "7",
    "8",
    "9",
    "10",
    "11",
    "12",
    "13",
    "13.1",
    "14",
    "15",
    "16",
    "17",
    "18",
    "19",
    "20",
    "21",
    "22",
    "23",
    "24",
    "24.1",
    "25",
    "26",
    "27",
    "28",
    "29",
    "29.1",
    "29.2",
    "30",
    "30.1",
    "31",
    "32",
    "33",
    "34",
    "35",
    "36",
    "37",
    "38",
    "39",
    "40",
    "41",
    "42",
    "43",
    "44",
    "45",
    "46",
    "47",
    "48",
    "49",
    "50",
    "51",
    "52",
    "53",
    "54",
    "55",
    "56",
    "57",
    "58",
    "59",
    "60",
    "61",
    "62",
    "63",
    "64",
    "65",
    "66",
    "67",
    "68",
    "69",
    "70",
    "71",
    "72",
    "73",
    "74",
    "74.1",
    "75",
    "75.1",
    "75.2",
    "76",
    "77",
    "78",
)

FORM_CONTENT_COUNTS = {
    "authority.ontario-rules-civil-form-content": 188,
    "authority.ontario-rules-civil-estate-form-content": 54,
    "authority.ontario-small-claims-form-content": 46,
}


def test_ontario_release_builds_through_the_public_registry(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = registry.issue("issue.jurisdiction-and-forum")

        assert registry.release_id == "release.ontario-civil-procedure-v1"
        assert room.issue_id == "issue.jurisdiction-and-forum"
        assert room.coverage.value == "skeleton"
        assert room.verification_status.value == "needs_review"
        assert room.limits


def test_every_official_civil_court_form_version_is_navigable() -> None:
    release = compile_release(ONTARIO_RELEASE)

    assert len(release.forms) == sum(FORM_CONTENT_COUNTS.values()) == 288
    assert all(form.required_items or form.content_refs for form in release.forms)

    authorities = {item.authority_id: item for item in release.authorities}
    assert {
        authority_id: sum(
            provision.parent_provision_id is None
            for provision in authorities[authority_id].provisions
        )
        for authority_id in FORM_CONTENT_COUNTS
    } == FORM_CONTENT_COUNTS


def test_ontario_rules_catalog_is_complete_ordered_and_source_dated(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        excerpt = registry.authority_excerpt(
            "authority.rules-of-civil-procedure",
            limit=None,
        )
        authority = excerpt.authority
        catalog = tuple(
            provision
            for provision in excerpt.provisions
            if provision.catalog is not None
        )

        assert authority.consolidation_from.isoformat() == "2026-09-01"
        assert authority.currency_date.isoformat() == "2026-09-01"
        assert authority.last_amendment == "O. Reg. 275/26"
        assert authority.verified_on.isoformat() == "2026-09-03"
        assert len(catalog) == 679
        assert [provision.catalog.order for provision in catalog] == list(range(1, 680))
        assert (
            sum(provision.catalog.status.value == "in_force" for provision in catalog)
            == 655
        )
        assert (
            sum(provision.catalog.status.value == "revoked" for provision in catalog)
            == 24
        )
        assert (
            tuple(dict.fromkeys(provision.catalog.rule_number for provision in catalog))
            == OFFICIAL_RULE_ORDER
        )
        assert all(
            provision.text is not None
            and provision.text_sha256
            == hashlib.sha256(provision.text.encode()).hexdigest()
            and str(provision.official_locator).startswith(
                "https://www.ontario.ca/laws/regulation/900194"
            )
            and provision.as_of_date == authority.currency_date
            and provision.verification_status.value == "verified"
            and provision.catalog.rule_official_locator is not None
            for provision in catalog
        )

        provision_ids = [provision.provision_id for provision in catalog]
        after_rule_68 = provision_ids.index("provision.rules-68.07") + 1
        assert provision_ids[after_rule_68 : after_rule_68 + 4] == [
            "provision.rules-69",
            "provision.rules-70",
            "provision.rules-71",
            "provision.rules-72.01",
        ]
        assert provision_ids[-1] == "provision.rules-78"


def test_ontario_rules_catalog_retrieves_exact_text_across_the_source(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        queries = {
            "electronic signatures": "provision.rules-4.01.1.subrule-1",
            "discovery plan": "provision.rules-29.1.03.subrule-1",
            "authentication certificate appointment": "provision.rules-74.14.1",
            "summary trial": "provision.rules-76.12.subrule-1",
            "rule 78 revoked": "provision.rules-78",
        }
        for query, expected_id in queries.items():
            result = registry.search(query, record_kinds={"provision"}, limit=20)
            assert expected_id in {hit.record_id for hit in result.hits}

        discovery = registry.provision("provision.rules-30.04")
        whole_rule_revocation = registry.provision("provision.rules-69")
        assert discovery.text is not None
        assert "inspection" in discovery.text.casefold()
        assert discovery.catalog is not None
        assert discovery.catalog.title == "Inspection of Documents"
        assert whole_rule_revocation.catalog is not None
        assert whole_rule_revocation.catalog.status.value == "revoked"


def test_authority_retrieval_preserves_authored_source_order(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = get_authority(
            registry,
            "authority.scj-consolidated-civil-provincial-practice-direction",
            provision_ids={
                "provision.scj-civil-pd-39",
                "provision.scj-civil-pd-118",
                "provision.scj-civil-pd-119",
                "provision.scj-civil-pd-120",
            },
        )

    assert tuple(provision.provision_id for provision in result.provisions) == (
        "provision.scj-civil-pd-39",
        "provision.scj-civil-pd-118",
        "provision.scj-civil-pd-119",
        "provision.scj-civil-pd-120",
    )

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            "issue.order-effect-and-endorsement",
            max_depth=3,
        )
    selected = {
        "provision.scj-civil-pd-39",
        "provision.scj-civil-pd-118",
        "provision.scj-civil-pd-119",
        "provision.scj-civil-pd-120",
    }
    assert tuple(
        provision.provision_id
        for provision in journey.provisions
        if provision.provision_id in selected
    ) == (
        "provision.scj-civil-pd-39",
        "provision.scj-civil-pd-118",
        "provision.scj-civil-pd-119",
        "provision.scj-civil-pd-120",
    )


def test_every_rule_group_is_declared_by_a_palace_room(
    ontario_registry: Path,
) -> None:
    release = compile_release(ONTARIO_RELEASE)
    declared: dict[str, set[str]] = {}

    with Registry.open(ontario_registry) as registry:
        for issue in release.issues:
            for rule_number in issue.rule_groups:
                group = registry.rule_group(rule_number)
                declared.setdefault(rule_number, set()).add(group.status.value)

    assert tuple(rule for rule in OFFICIAL_RULE_ORDER if rule in declared) == (
        OFFICIAL_RULE_ORDER
    )
    wholly_revoked = {"69", "70", "71", "78"}
    assert all(
        rule in wholly_revoked or "in_force" in statuses
        for rule, statuses in declared.items()
    )


def test_palace_exploration_preserves_official_rule_order(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, "issue.parties-and-joinder")
        discovery = explore_issue(
            registry,
            "issue.discovery-and-documentary-production",
        )

    assert tuple(group.number for group in exploration.rule_groups) == (
        "5",
        "6",
        "6.1",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "15",
    )
    assert tuple(group.number for group in discovery.rule_groups) == (
        "29.1",
        "29.2",
        "30",
        "30.1",
        "31",
        "32",
        "33",
        "34",
        "35",
    )


def test_ontario_release_exposes_cross_cutting_navigation(
    ontario_registry: Path,
) -> None:
    journeys = (
        ("issue.service", "issue.computation-and-extension-of-time"),
        ("issue.commencing-proceedings", "issue.forms-and-filing"),
        ("issue.jurisdiction-and-forum", "issue.regional-practice"),
        ("issue.pleadings-and-default", "issue.remedies-and-discretionary-relief"),
        ("issue.trial-and-evidence", "issue.proof-burdens-and-evidentiary-support"),
        (
            "issue.settlement-and-offers",
            "issue.common-misconceptions-and-out-of-scope-routing",
        ),
    )

    with Registry.open(ontario_registry) as registry:
        for lifecycle_id, cross_cutting_id in journeys:
            neighborhood = registry.issue_neighborhood(lifecycle_id, max_depth=1)
            rooms = {room.issue_id: room for room in neighborhood.issues}
            edge_keys = {
                (edge.source_issue_id, edge.relation.value, edge.target_id)
                for edge in neighborhood.issue_edges
            }

            assert cross_cutting_id in rooms
            assert rooms[cross_cutting_id].limits
            assert (cross_cutting_id, "affects", lifecycle_id) in edge_keys


def test_ontario_release_corrects_automatic_default_after_defence_time(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = registry.search(
            "i am automatically in default as soon as my defence deadline passes"
        )
        premise = registry.premise(result.hits[0].record_id)
        neighborhood = registry.issue_neighborhood(premise.issue_ids[0])

        assert premise.determination.value == "contradicted"
        assert {
            attachment.edge.target_id for attachment in neighborhood.attachments
        } >= {
            "provision.rules-18.01",
            "provision.rules-19.01-1-and-5",
            "proposition.defence-period-does-not-automatically-note-default",
            "proposition.defence-may-be-delivered-before-noting-default",
            "form.statement-of-defence-18a",
        }
        assert registry.form("form.statement-of-defence-18a").form_number == "18A"


def test_ontario_release_exposes_the_bounded_ontario_defence_formula(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        neighborhood = registry.issue_neighborhood(
            "issue.statement-of-defence-after-service"
        )
        deadline_id = next(
            attachment.edge.target_id
            for attachment in neighborhood.attachments
            if attachment.edge.target_kind.value == "deadline"
        )
        formula = registry.deadline(deadline_id)

        assert formula.offset == 20
        assert formula.counting_convention.value == "calendar_days"
        assert formula.roll_rule.value == "next_business_day"
        assert {
            condition.fact_key: condition.expected_value
            for condition in formula.conditions
        } == {
            "service-location": "ontario",
            "notice-of-intent-delivered": False,
            "prescribed-time-modified": False,
        }
        assert formula.calendar_id == "calendar.ontario-rules-2026"
