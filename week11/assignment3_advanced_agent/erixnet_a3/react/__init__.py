"""EriXNet A3 — Phase 1 ReAct 14-Candidate Engine (subpackage entry).

Stage 2-A Step 1: MINIMAL SKELETON + module interfaces only.
No Matcher / Parser / Executor / Logger logic is implemented yet
(interfaces raise ``NotImplementedError`` until their own step).

Approved basis (read-only references, do not edit):
- ``docs/phase1_react_engine_design.md`` (SHA 401a44c78269605d…) — design §0/§1/§3/§5–§13
- ``reports/stage2_preimplementation_audit/07_codegen_rubric_closure.md`` — Q-C1 rubric closure
- ``reports/stage2_preimplementation_audit/08_g1_s3_consistency.md`` — Option B (final authority on CodeGen gates)
- User approval: Q-C1.1–Q-C1.6 + Stage 2 (phased 2-A/2-B/2-C), 2026-11-27

Design §1 / Q10 naming note: the approved Q9 file list names the agent
module ``react_agent.py``; the Q10 path ``erixnet_a3.react.advanced_agent``
is provided as a module alias below so BOTH approved paths resolve.
"""

import sys as _sys

from .capability_matcher import (
    CandidateRuntimeStatus,
    CandidateScore,
    CapabilityMatcher,
)
from .decision_logger import (
    VALIDATION_CHAIN,
    DecisionLogger,
    DecisionValidator,
    PromptAssembler,
    RecordBuilder,
)
from .react_agent import (
    TERMINATIONS,
    AdvancedAgent,
    ReactConfig,
    TaskResult,
    run_react_task,
)
from .react_executor import CODEGEN_PENDING_RESULT, ReactExecutor

from . import react_agent as _react_agent
# Q10-approved path alias: erixnet_a3.react.advanced_agent.run_react_task
_sys.modules[__name__ + ".advanced_agent"] = _react_agent

__all__ = [
    "AdvancedAgent",
    "CandidateRuntimeStatus",
    "CandidateScore",
    "CapabilityMatcher",
    "CODEGEN_PENDING_RESULT",
    "DecisionLogger",
    "DecisionValidator",
    "PromptAssembler",
    "RecordBuilder",
    "ReactConfig",
    "ReactExecutor",
    "TERMINATIONS",
    "TaskResult",
    "VALIDATION_CHAIN",
    "run_react_task",
]
