"""SkyeQL Multi-Eval Blueprint Verifier Plugins & Standardized 3-Turn Coaching Core."""

from .coaching_core import (
    ALLOWED_DEFAULT_PREFIXES,
    BANNED_PROMPT_PATTERNS,
    BLOCKED_FRONTIER_PREFIXES,
    CoachingEngine,
    FrontierModelBlockedError,
    OpenRouterCoachClient,
    PromptLeakageError,
    audit_diagnostic_leakage,
    audit_prompt_leakage,
    build_openrouter_payload,
    clean_no_dashes,
    compute_trace_passport,
    is_sealed_holdout,
    validate_non_frontier_model,
)
from .edgecalc_fp64 import EdgecalcFp64Plugin
from .mocha_physics import MochaPhysicsPlugin
from .pos_dependency import PosDependencyPlugin
from .robotics_suite import ROBOTICS_25_TELEMETRY_SPECS, RoboticsSuitePlugin, compute_25_robotics_telemetry
from .saif_fim_dsr import SaifFimDsrPlugin
from .telephone_10hop import Telephone10HopPlugin
from .vision_rail import VisionRailPlugin


def load_all_plugins() -> dict[str, object]:
    plugins = [
        MochaPhysicsPlugin(),
        VisionRailPlugin(),
        SaifFimDsrPlugin(),
        Telephone10HopPlugin(),
        EdgecalcFp64Plugin(),
        RoboticsSuitePlugin(),
        PosDependencyPlugin(),
    ]
    return {p.eval_id: p for p in plugins}


__all__ = [
    "ALLOWED_DEFAULT_PREFIXES",
    "BANNED_PROMPT_PATTERNS",
    "BLOCKED_FRONTIER_PREFIXES",
    "CoachingEngine",
    "EdgecalcFp64Plugin",
    "FrontierModelBlockedError",
    "MochaPhysicsPlugin",
    "OpenRouterCoachClient",
    "PosDependencyPlugin",
    "PromptLeakageError",
    "ROBOTICS_25_TELEMETRY_SPECS",
    "RoboticsSuitePlugin",
    "SaifFimDsrPlugin",
    "Telephone10HopPlugin",
    "VisionRailPlugin",
    "audit_diagnostic_leakage",
    "audit_prompt_leakage",
    "build_openrouter_payload",
    "clean_no_dashes",
    "compute_25_robotics_telemetry",
    "compute_trace_passport",
    "is_sealed_holdout",
    "load_all_plugins",
    "validate_non_frontier_model",
]
