# Generated source ownership

Update scripts own complete generated source families under `data/`:

- `scripts/update_operational_catalogs.py` owns the seven operational authority
  files and `manifests/operational-sources-v1.json` that it emits.
- `scripts/update_rules_catalog.py` owns every file under `rule_groups/`. A
  currency change also requires a reviewed change to
  `authorities/rules-of-civil-procedure.yaml`.
- `scripts/update_legislation_catalogs.py` owns its ten statute and regulation
  authority files.
- `scripts/update_ontario_procedure_legislation.py` owns the authority files and
  source manifest selected by each package profile. `civil-supporting` is a
  separate source family and must be regenerated and reviewed together.
- `scripts/update_court_form_records.py` owns the generated form authorities,
  catalogues, and source manifests selected by its profile. Hash-bound legacy
  text overrides are reviewed inputs.
- `scripts/update_family_procedure_records.py` owns the family release manifest,
  Family Law Rules authority, Rule groups, navigation bundle, and Rules source
  manifest under `ontario-family-procedure-v1/`.
- `scripts/update_court_form_records.py --profile family` owns the family
  form-content authority, generated forms, and form source manifest in that
  release.
- `scripts/update_family_guidance_records.py` owns the 19 official-guidance
  authorities and guidance source manifest in the family release.
- `scripts/update_criminal_ocj_records.py` and
  `scripts/update_criminal_scj_records.py` own their respective criminal Rules
  packages. `scripts/update_criminal_guidance_records.py` owns the 27
  province-wide criminal-practice and court-access authorities and their source
  manifest.
- `scripts/update_criminal_operational_records.py` owns the OCJ operational-form
  catalogue, extracted form and guide authorities, and source manifest. Its
  hash-bound text override is a reviewed input.
- `scripts/update_criminal_regional_records.py` owns the location-specific OCJ
  and SCJ criminal-practice authorities and source manifest.
- `scripts/update_criminal_appeal_records.py` owns the Court of Appeal criminal
  Rules authority, recursive Rule groups, navigation bundle, and source manifest.
- `scripts/update_criminal_appeal_guidance_records.py` owns the current Court of
  Appeal criminal-practice authorities and their source manifest.
- `scripts/update_federal_insolvency_records.py`,
  `scripts/update_federal_criminal_records.py`, and
  `scripts/update_shared_federal_records.py` own their declared Justice Laws
  authorities and source manifests.
- `scripts/update_federal_courts_records.py` owns the governing Federal Courts
  authorities and source manifest.
- `scripts/update_federal_court_form_records.py` owns the current Federal Courts
  form records and their reconciled source manifest.
- `scripts/update_federal_court_practice_records.py` owns the Federal Court's
  consolidated general, filing, deadline, and Registry guidance records and
  their source manifests.
- `scripts/update_federal_court_appeal_practice_records.py` and
  `scripts/update_federal_court_appeal_form_records.py` own the Federal Court of
  Appeal guidance, administrative form, and source manifests.
- `scripts/update_federal_court_specialized_legislation.py`,
  `scripts/update_federal_court_specialized_practice_records.py`, and
  `scripts/update_federal_court_model_order_records.py` own the specialized
  legislation, guidance, model documents, and source manifests. The model-order
  `text-overrides/model-*.txt` files are hash-bound reviewed inputs.
- `scripts/update_federal_court_immigration_legislation.py`,
  `scripts/update_federal_court_immigration_form_records.py`, and
  `scripts/update_federal_court_immigration_practice_records.py` own the
  immigration and citizenship sources, forms, and source manifests.

Do not hand-edit generated files. The scripts keep `--check`
read-only. Regenerate and review a whole family together so its manifest and
source files cannot describe different versions.

The three `manifests/source-review-*.json` files are review records, not updater
outputs. Other release-source files are hand-authored.

## Review history

`scripts/check_source_review_records.py` checks each source approval against the
Git commits in which it was made. Those commits are in the maintainer's private
repository. This public repository starts from a single release commit, so that
check cannot pass here. Installing, building and querying do not use it.
