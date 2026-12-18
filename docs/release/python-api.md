# Python API boundary

MCP is the primary product interface. The package also has a small public Python
surface for building a registry and invoking the same six retrieval and
navigation operations directly.

The documented top-level imports are:

```text
AuthorityResult                 RegistryIntegrityFailure
CalculationBasis                get_calculation_basis
CompilationIssue                RegistryQueryError
CompiledRelease                 RegistryQueryFailure
GroundedJourneyRoom             ReleaseArtifacts
IssueExplorationResult          ReleaseBuildError
IssueJourneyResult              ReleaseBuildFailure
JourneyEdge                     ReleaseCompilationError
PalaceSearchHit                 RuleConfirmationResult
PalaceSearchMatch               SourceReference
PalaceSearchResult              ProfileBuildError
ProfileBuildFailure             build_profile
RecordNotFound                  build_release
Registry                        compile_profile
RegistryClosedError             confirm_rule
RegistryIntegrityError          explore_issue
                                explore_issue_journey
                                get_authority
                                search_palace
                                compile_release
```

These names may still change before 1.0, but a change requires an engine-version
change and release note. Everything else under `ontario_civil_procedure` is
private unless another public namespace documents it.

The experimental-only semantic interfaces are:

```text
AnalysisRequest
DeadlineCheckResult
GroundedPacket
analyze_ontario_civil_procedure
check_deadline
```

They require an exact issue or formula identifier and are not MCP tools. They do
not represent a legal-strategy, false-premise, or deadline product commitment,
and they have no top-level aliases.

## 0.7.0 — calculation-basis retrieval

`get_calculation_basis(registry, formula_ref, release_ref)` retrieves a versioned
read-only `CalculationBasis`; MCP exposes the same two arguments against its
open registry. Construct the exact release reference as
`f"{registry.release_id}@{registry.release_digest}"`. A different or unpinned
release is refused. The schema is `calculation-basis/1`; `basis_digest` is SHA-256
of UTF-8 canonical JSON of every other field (sorted keys, compact separators,
Unicode retained). The result includes the formula's required inputs and
conditions, formula/calendar governing references, calendar bounds and holidays,
and source/effective dates and recorded verification statuses. Missing dates and
unreviewed statuses remain explicit. The caller owns applicability, freshness,
and calculations; no Matter facts enter this operation. The experimental
calculator is unchanged and is not promoted by this addition.

Local obtainability: run `uv sync --extra dev --locked` in an owner-authorized
checkout, then `build_profile("data/profiles/ontario-civil-procedure-v1.yaml",
"build/ontario-civil-procedure-v1")` into an absent directory. Open that directory
with `Registry.open` and obtain its exact release reference. This is a local
build, not a published release. The code is
Apache-2.0; official text in a built registry keeps its publishers' terms (see
`data/README.md` in the repository).

0.7.1 limits governing-provision payloads to exact identity, locator, text hash,
status and source/review/effective dates. Provision prose and catalog bodies are
not part of a calculation basis; retrieve source text separately when needed.

By default, MCP text fallbacks use compact JSON while retaining the complete
structured result. Source text, metadata, continuation signals and
calculation-basis digest payloads are unchanged.

The optional MCP `--readable` mode returns retrieval evidence as one text block,
with verbatim sources and reviewed statements. It omits index diagnostics,
source text checksums and reverse issue membership. Retrieval tools have no
structured output in this mode; calculation basis and the direct Python API
remain structured. The default MCP representation is unchanged.

Search excludes a descendant from direct-source results when a returned ancestor
already contains its exact text with matching review status and dates, and any
explicit provision and Rule statuses match. Locator-only ancestors and
descendants with distinct text, status or dates remain eligible.

`get_authority` accepts an authority ID, title or citation. Exact title/citation
matches take precedence over text search; ambiguous matches return choices.
A query matching a source pinpoint resolves that address before text search;
Rules authorities also accept bare Rule numbers. Exact queries keep bounded
ancestor context without padding the response with neighbouring provisions.
An explicit provision batch retains valid records and reports missing or
wrong-authority IDs in `missing_provision_ids`. If every requested ID is missing,
the result contains no provisions. `confirm_rule` can return nearby headings for
a missing numbered rule, with the original input in `unresolved_reference`.
Those headings provide navigation; they do not confirm the requested provision.
