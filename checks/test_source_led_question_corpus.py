from __future__ import annotations

from pathlib import Path

from agent_checks.source_led_question_corpus import SOURCE_LED_QUESTIONS
from ontario_civil_procedure import Registry


def test_source_led_questions_point_to_openable_provisions(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for question in SOURCE_LED_QUESTIONS:
            ids_by_authority: dict[str, list[str]] = {}
            for provision_id in question.required_provision_ids:
                authority_id = registry.provision(provision_id).authority_id
                ids_by_authority.setdefault(authority_id, []).append(provision_id)
            opened = {
                item.provision_id
                for authority_id, provision_ids in ids_by_authority.items()
                for item in registry.authority_excerpt(
                    authority_id,
                    provision_ids=provision_ids,
                ).provisions
            }
            assert opened == set(question.required_provision_ids)
