"""Compile and retrieve reviewed Ontario civil-procedure records."""

from .authorities import get_authority
from .calculation_basis import CalculationBasis, get_calculation_basis
from .compiler import (
    CompilationIssue,
    ReleaseCompilationError,
    compile_release,
)
from .model import CompiledRelease
from .packets import (
    AuthorityResult,
    GroundedJourneyRoom,
    IssueExplorationResult,
    IssueJourneyResult,
    JourneyEdge,
    PalaceSearchHit,
    PalaceSearchMatch,
    PalaceSearchResult,
    RuleConfirmationResult,
    SourceReference,
)
from .palace import explore_issue, explore_issue_journey, search_palace
from .profile import (
    ProfileBuildError,
    ProfileBuildFailure,
    build_profile,
    compile_profile,
)
from .registry import (
    RecordNotFound,
    Registry,
    RegistryClosedError,
    RegistryIntegrityError,
    RegistryIntegrityFailure,
    RegistryQueryError,
    RegistryQueryFailure,
)
from .release import (
    ReleaseArtifacts,
    ReleaseBuildError,
    ReleaseBuildFailure,
    build_release,
)
from .rules import confirm_rule

__all__ = [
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
]
