"""Stable YAML serialization for generated authority records."""

from __future__ import annotations

import yaml

from .model import Authority, Provision


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


def authority_yaml(authority: Authority) -> str:
    """Serialize an authority in the repository's stable human-readable form."""

    value = {
        "authority_id": authority.authority_id,
        **(
            {"provision_id_prefix": authority.provision_id_prefix}
            if authority.provision_id_prefix is not None
            else {}
        ),
        **(
            {"rule_query_prefixes": list(authority.rule_query_prefixes)}
            if authority.rule_query_prefixes
            else {}
        ),
        "authority_kind": authority.authority_kind.value,
        "title": authority.title,
        "citation": authority.citation,
        "official_url": str(authority.official_url),
        **(
            {"consolidation_from": authority.consolidation_from}
            if authority.consolidation_from is not None
            else {}
        ),
        **(
            {"currency_date": authority.currency_date}
            if authority.currency_date is not None
            else {}
        ),
        **(
            {"last_amendment": authority.last_amendment}
            if authority.last_amendment is not None
            else {}
        ),
        "provisions": [_provision_value(item) for item in authority.provisions],
        "as_of_date": authority.as_of_date,
        "verified_on": authority.verified_on,
        "verification_status": authority.verification_status.value,
        "official_source": str(authority.official_source),
        **(
            {"effective_on": authority.effective_on}
            if authority.effective_on is not None
            else {}
        ),
        **(
            {"effective_until": authority.effective_until}
            if authority.effective_until is not None
            else {}
        ),
    }
    return yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    )


def _provision_value(provision: Provision) -> dict[str, object]:
    return {
        "provision_id": provision.provision_id,
        "authority_id": provision.authority_id,
        **(
            {"parent_provision_id": provision.parent_provision_id}
            if provision.parent_provision_id is not None
            else {}
        ),
        "pinpoint": provision.pinpoint,
        **({"heading": provision.heading} if provision.heading is not None else {}),
        **({"text": provision.text} if provision.text is not None else {}),
        **(
            {"text_sha256": provision.text_sha256}
            if provision.text_sha256 is not None
            else {}
        ),
        **(
            {"official_locator": str(provision.official_locator)}
            if provision.official_locator is not None
            else {}
        ),
        "as_of_date": provision.as_of_date,
        "verified_on": provision.verified_on,
        "verification_status": provision.verification_status.value,
        "official_source": str(provision.official_source),
        **(
            {"effective_on": provision.effective_on}
            if provision.effective_on is not None
            else {}
        ),
        **(
            {"effective_until": provision.effective_until}
            if provision.effective_until is not None
            else {}
        ),
    }
