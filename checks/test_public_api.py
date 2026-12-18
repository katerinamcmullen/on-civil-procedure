from __future__ import annotations

import ontario_civil_procedure
import ontario_civil_procedure.experimental as experimental

PUBLIC_NAMES = {
    "AuthorityResult",
    "CalculationBasis",
    "CompilationIssue",
    "CompiledRelease",
    "GroundedJourneyRoom",
    "IssueExplorationResult",
    "IssueJourneyResult",
    "JourneyEdge",
    "PalaceSearchHit",
    "PalaceSearchMatch",
    "PalaceSearchResult",
    "ProfileBuildError",
    "ProfileBuildFailure",
    "RecordNotFound",
    "Registry",
    "RegistryClosedError",
    "RegistryIntegrityError",
    "RegistryIntegrityFailure",
    "RegistryQueryError",
    "RegistryQueryFailure",
    "ReleaseArtifacts",
    "ReleaseBuildError",
    "ReleaseBuildFailure",
    "ReleaseCompilationError",
    "RuleConfirmationResult",
    "SourceReference",
    "build_profile",
    "build_release",
    "compile_profile",
    "compile_release",
    "confirm_rule",
    "explore_issue",
    "explore_issue_journey",
    "get_authority",
    "get_calculation_basis",
    "search_palace",
}
EXPERIMENTAL_NAMES = {
    "AnalysisRequest",
    "DeadlineCheckResult",
    "GroundedPacket",
    "analyze_ontario_civil_procedure",
    "check_deadline",
}


def test_documented_python_import_surfaces_are_distinct() -> None:
    assert set(ontario_civil_procedure.__all__) == PUBLIC_NAMES
    assert set(experimental.__all__) == EXPERIMENTAL_NAMES
    assert all(hasattr(ontario_civil_procedure, name) for name in PUBLIC_NAMES)
    assert all(hasattr(experimental, name) for name in EXPERIMENTAL_NAMES)
    assert not any(
        hasattr(ontario_civil_procedure, name) for name in EXPERIMENTAL_NAMES
    )
