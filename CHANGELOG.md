# Changelog

## Unreleased

- License the project under Apache-2.0 and state the separate terms of the
  official source text in `data/README.md`.
- Add an optional MCP `--readable` mode that returns retrieval evidence as one
  readable text with verbatim sources; the default keeps structured results
  with compact JSON text.
- Omit a direct source hit when a returned ancestor already contains its exact
  text with matching statuses and dates.
- Let `get_authority` resolve exact titles, citations, pinpoints and bare Rule
  numbers before text search, and report missing or wrong-authority provision
  IDs in `missing_provision_ids`.
- Offer nearby Rule choices with the original input in `unresolved_reference`
  when `confirm_rule` receives a missing numbered rule.
- Mark room grounding as truncated when search omits attached forms, and keep
  paragraph ranges and part context in search citations.

## 0.7.1 — unreleased

- Limit calculation-basis provisions to exact identity, locator, text hash,
  status and source, review and effective dates.

## 0.7.0 — unreleased

- Add read-only `get_calculation_basis` and its MCP tool, returning a versioned
  formula, calendar and governing-source basis pinned to an exact release.

## 0.6.0 — unreleased

- Navigate authority-qualified parent-rule references through bounded exact
  provision choices when no exact parent record exists.
- Return bounded exact provision evidence with Palace search results.
- Expose outgoing non-hierarchical issue-route hints with Palace search hits.
- Accept up to 64 unique searchable terms after common stopword removal.
- Let `get_authority` search within a known source while prioritizing ancestors
  across leading recursive matches and preserving bounded nearby context.

## 0.5.0 — unreleased

- Move exact-issue analysis and deadline calculation under
  `ontario_civil_procedure.experimental` and remove their old top-level aliases.
