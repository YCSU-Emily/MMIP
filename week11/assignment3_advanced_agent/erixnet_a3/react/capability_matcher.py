"""CapabilityMatcher — objective 14-candidate scorer (IMPLEMENTED, Step 2).

Sole objective source of candidate data (design §3.2 line 109, C7):
``candidates[14]`` frozen fields (``id/type/verified/base/gates/final/
reason``) plus ``runtime_status`` come ONLY from this matcher. Any
candidate score / availability / list returned by the LLM is never
trusted and never written into frozen fields.

Scoring contract (final authority: design §5, audit 07 §3 + 08 Option B):
- 14 candidates = 2 Skills + 11 Functions + ``self_code_generation``;
  unique ids aligned with the Frozen Schema enum (R1 re-checks per record).
- 13 tool candidates: deterministic rule engine (architecture §5.1–5.4):
  base from capability-domain coverage of the ORIGINAL task text via the
  frozen lexicon L; gates G1–G5 with ORIGINAL semantics
  (``docs/phase1_architecture.md`` §5.2): G1 ≤ 1, G2 ≤ 1, G3 ≤ 2,
  G4 = 0, G5 = 0. G1 applies to the 13 tools only (Q-C1.1 / 08).
- CodeGen (``self_code_generation``, Option B — audit 08 §6, approved):
    S0: D(task) = ∅             -> base 0
    S2: D(task) ≠ ∅ ∧ gap = ∅   -> base 2
    S3: gap(task) ≠ ∅           -> base 3   (= CodeGen eligibility)
  where D(task)/gap come from the ORIGINAL task text via frozen lexicon
  L (Q-C1.3; any L change needs new approval). gates = [] always,
  final == base always. subgoal_type (LLM) is NEVER a score input
  (audit 07 §4); the only consumer is ``is_codegen_claim_mismatch``
  (audit flag per Q-C1.4).
- No LLM payload, no candidate scores, no subgoal_type is accepted by
  this class: the authoritative inputs are (task, state, registries).

Safety: this module never generates, compiles, imports or executes any
code (no eval/exec; no external process invocation). Phase 1 CodeGen
path returns only CODEGEN_PENDING (owned by ``react_executor``, tested
in Step 1).

Status: Stage 2-A Step 2 — implemented. Backup of Step 1 interface:
``reports/stage2_a/backups/capability_matcher.py.pre-step2``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # light imports: no runtime coupling
    from erixnet_a3.function_registry import FunctionRegistry
    from erixnet_a3.skill_registry import SkillRegistry

#: Frozen Schema candidate ids (14; design §3 / R1). Canonical reference
#: for the matcher's ordered row construction (C2). DO NOT REORDER.
CANDIDATE_IDS: tuple[str, ...] = (
    # 2 Skills
    "image_quality_analysis",
    "image_geometry_transform",
    # 11 Functions
    "acquire_photo_pair",
    "inspect_image",
    "detect_keypoints",
    "match_features",
    "estimate_homography",
    "stitch_images",
    "evaluate_stitch",
    "save_artifacts",
    "stt_transcribe",
    "tts_synthesize",
    "audio_record",
    # 14th
    "self_code_generation",
)

#: Candidate type per Frozen Schema ``type`` enum
#: (["function", "skill", "codegen"], docs/decision_record_schema.json L55).
CANDIDATE_TYPE: dict[str, str] = {
    "image_quality_analysis": "skill",
    "image_geometry_transform": "skill",
    "acquire_photo_pair": "function",
    "inspect_image": "function",
    "detect_keypoints": "function",
    "match_features": "function",
    "estimate_homography": "function",
    "stitch_images": "function",
    "evaluate_stitch": "function",
    "save_artifacts": "function",
    "stt_transcribe": "function",
    "tts_synthesize": "function",
    "audio_record": "function",
    "self_code_generation": "codegen",
}

#: Frozen capability lexicon L (Q-C1.2/3 — initial entries approved:
#: §10.2 frequency-domain seed + 13-candidate capability domain tags).
#: domain -> keywords; matched case-insensitively against the ORIGINAL
#: task text only. ANY addition/deletion/rewrite requires NEW explicit
#: user approval (Q-C1.3).
CAPABILITY_LEXICON: dict[str, tuple[str, ...]] = {
    "frequency_domain": (
        "fft", "dft", "fourier", "spectral", "spectrum", "wavelet",
        "moire", "moiré",
        "頻率", "頻域", "頻譜", "網紋", "莫爾",
    ),
    "image_quality": (
        "quality", "品質", "模糊", "blur", "blurry",
        "low-light", "low light", "低光", "低照度",
        "noise", "噪點", "sharpness",
    ),
    "geometry_transform": (
        "rotate", "旋轉", "crop", "裁切", "resize", "縮放",
        "perspective", "透視", "align", "對齊", "幾何轉換",
    ),
    "keypoint_detection": (
        "keypoint", "關鍵點", "特徵點", "角點",
    ),
    "feature_matching": (
        "feature match", "feature matching", "特徵比對", "比對特徵",
    ),
    "homography": (
        "homography", "單應",
    ),
    "stitching": (
        "stitch", "拼接", "全景", "panorama",
    ),
    "stitch_evaluation": (
        "stitch quality", "拼接品質", "拼接結果", "evaluate stitch", "評估拼接",
    ),
    "image_acquisition": (
        "拍照", "拍攝", "capture", "acquire photo", "取得照片",
    ),
    "artifact_saving": (
        "save", "儲存", "保存", "存檔", "匯出", "export",
    ),
    "stt": (
        "stt", "speech-to-text", "語音辨識", "轉錄", "transcribe",
        "聽寫", "語音轉文字",
    ),
    "tts": (
        "tts", "text-to-speech", "語音合成", "朗讀", "read aloud",
        "語音說出", "合成語音",
    ),
    "audio_recording": (
        "recording", "recorder", "錄音", "錄下", "錄製",
    ),
}

#: Capability domains provided by each of the 13 tool candidates
#: (frozen; source: architecture §4 skill/function definitions).
CANDIDATE_DOMAINS: dict[str, frozenset[str]] = {
    "image_quality_analysis": frozenset({"image_quality"}),
    "image_geometry_transform": frozenset({"geometry_transform"}),
    "acquire_photo_pair": frozenset({"image_acquisition"}),
    "inspect_image": frozenset({"image_quality"}),
    "detect_keypoints": frozenset({"keypoint_detection"}),
    "match_features": frozenset({"feature_matching"}),
    "estimate_homography": frozenset({"homography", "geometry_transform"}),
    "stitch_images": frozenset({"stitching", "geometry_transform"}),
    "evaluate_stitch": frozenset({"stitch_evaluation"}),
    "save_artifacts": frozenset({"artifact_saving"}),
    "stt_transcribe": frozenset({"stt"}),
    "tts_synthesize": frozenset({"tts"}),
    "audio_record": frozenset({"audio_recording"}),
}

#: Union of domains the 13 tools can provide (derived, read-only).
PROVIDED_DOMAIN_UNION: frozenset[str] = frozenset().union(
    *(CANDIDATE_DOMAINS.values()))

#: G2 — state keys each candidate needs (architecture §5.2 prerequisite
#: rule; pipeline order from A2 function signatures).
REQUIRED_STATE_KEYS: dict[str, tuple[str, ...]] = {
    "acquire_photo_pair": (),
    "inspect_image": ("input_images",),
    "detect_keypoints": ("input_images",),
    "match_features": ("keypoints",),
    "estimate_homography": ("matches",),
    "stitch_images": ("homography",),
    "evaluate_stitch": ("stitched_image",),
    "save_artifacts": ("stitched_image",),
    "stt_transcribe": ("audio",),
    "tts_synthesize": ("text",),
    "audio_record": (),
    "image_quality_analysis": ("input_images",),
    "image_geometry_transform": ("input_images",),
}

#: G5 — state key holding the candidate's equivalent output artifact.
OUTPUT_STATE_KEYS: dict[str, str] = {
    "acquire_photo_pair": "input_images",
    "inspect_image": "inspection",
    "detect_keypoints": "keypoints",
    "match_features": "matches",
    "estimate_homography": "homography",
    "stitch_images": "stitched_image",
    "evaluate_stitch": "stitch_evaluation",
    "save_artifacts": "saved_artifacts",
    "stt_transcribe": "text",
    "tts_synthesize": "speech",
    "audio_record": "audio",
    "image_quality_analysis": "inspection",
    "image_geometry_transform": "transformed_image",
}

#: Historical execution verification ledger (READ-ONLY, design §2
#: ``historical_execution_verified``). All 13 tools verified by P1-B
#: formal evidence (SHA 11364fa4…). ``self_code_generation`` is
#: deliberately absent (never historically executed) -> verified=False.
VERIFIED_LEDGER: dict[str, bool] = {
    cid: True
    for cid in CANDIDATE_IDS
    if CANDIDATE_TYPE[cid] != "codegen"
}

#: Gate bounds, architecture §5.2 (G1 ≤1, G2 ≤1, G3 ≤2; G4/G5 = 0).
GATE_BOUNDS: dict[str, int] = {"G1": 1, "G2": 1, "G3": 2}

#: CodeGen base by state (Option B, audit 07 §3 / 08 §6).
_CODEGEN_BASE = {"S0": 0, "S2": 2, "S3": 3}


@dataclass(frozen=True)
class CandidateRuntimeStatus:
    """Per-candidate per-round runtime state (design §2; record example §4)."""

    runtime_importable: bool
    runtime_available: bool
    unavailable_reason: str | None
    current_execution_status: str  # pending/success/error/refused/codegen_pending/not_executed


@dataclass(frozen=True)
class CandidateScore:
    """One objective candidate row (frozen Schema fields + runtime_status)."""

    id: str
    type: str  # "function" | "skill" | "codegen" (Frozen Schema enum)
    verified: bool  # := historical_execution_verified (design §2)
    base: int
    gates: list[str] = field(default_factory=list)
    final: int = 0
    reason: str = ""
    runtime_status: CandidateRuntimeStatus | None = None


class CapabilityMatcher:
    """Deterministic 14-candidate scorer. Single objective source (C7).

    Authoritative inputs: ORIGINAL task text + state + registries.
    No LLM payload / candidate scores / subgoal_type is accepted (audit
    07 §4; Q-C1.2). ``match()`` returns exactly 14 rows in
    ``CANDIDATE_IDS`` order.
    """

    def __init__(
        self,
        task: str,
        state: dict,
        function_registry: "FunctionRegistry",
        skill_registry: "SkillRegistry",
    ) -> None:
        self.task = task
        self.state = dict(state or {})
        self.function_registry = function_registry
        self.skill_registry = skill_registry
        self._task_domains = self._detect_domains(self.task)
        self._gap = self._task_domains - PROVIDED_DOMAIN_UNION

    # ------------------------------------------------------------- detection
    @staticmethod
    def _detect_domains(text: str) -> frozenset[str]:
        """D(task): domains of the ORIGINAL task text via frozen lexicon L."""
        low = (text or "").lower()
        return frozenset(
            dom
            for dom, keywords in CAPABILITY_LEXICON.items()
            if any(kw.lower() in low for kw in keywords)
        )

    @property
    def task_domains(self) -> frozenset[str]:
        """D(task) — frozen-lexicon domains detected in the original task."""
        return self._task_domains

    @property
    def capability_gap(self) -> frozenset[str]:
        """gap(task) = D(task) − union(domains of the 13 tools)."""
        return self._gap

    @property
    def codegen_state(self) -> str:
        """S0 / S2 / S3 (Option B, audit 08 §6). S3 = CodeGen eligibility."""
        if not self._task_domains:
            return "S0"
        if self._gap:
            return "S3"
        return "S2"

    @staticmethod
    def is_codegen_claim_mismatch(subgoal_type: str, codegen_state: str) -> bool:
        """``codegen_claim_mismatch`` audit flag (Q-C1.4, audit 07 §4).

        Set when the LLM's self-declared subgoal_type claims a custom
        algorithm need while the Matcher's AUTHORITATIVE state says no
        (state != S3). Pure function; subgoal_type never feeds any score.
        """
        return subgoal_type == "custom_algorithm" and codegen_state != "S3"

    # ------------------------------------------------------------- rows
    def match(self) -> list[CandidateScore]:
        """Return exactly 14 objective candidate rows (ids == CANDIDATE_IDS)."""
        return [self._codegen_row() if cid == "self_code_generation"
                else self._tool_row(cid)
                for cid in CANDIDATE_IDS]

    def _tool_row(self, cid: str) -> CandidateScore:
        """Base (architecture §5.1) + G1–G5 (§5.2) for one 13-tool row."""
        state = self.state
        dom = CANDIDATE_DOMAINS[cid]
        providable = self._task_domains - self._gap
        overlap = dom & providable
        gates: list[str] = []
        why: list[str] = []

        if not self._task_domains:
            base = 0
            why.append("original task text matches no capability domain "
                       "in frozen lexicon L")
        elif not overlap:
            base = 0
            why.append("capability domain unrelated to task requirement")
            if self._gap:
                gates.append("G1")
                why.append("G1: task requires non-provided domain %s; "
                           "candidate is pixel-domain only"
                           % sorted(self._gap))
        else:
            full = providable <= dom
            base = 5 if full else 4
            why.append("domain coverage: %s" % ("full" if full else "partial"))
            missing = [k for k in REQUIRED_STATE_KEYS[cid] if k not in state]
            if missing:
                gates.append("G2")
                why.append("G2: missing state keys %s" % missing)

        if not VERIFIED_LEDGER.get(cid, False):
            gates.append("G3")
            why.append("G3: no historical execution verification")

        if cid == "audio_record" and "consent" not in state:
            gates.append("G4")
            why.append("G4: audio consent not granted")

        if OUTPUT_STATE_KEYS[cid] in state:
            gates.append("G5")
            why.append("G5: equivalent artifact already present")

        final = base
        for g in gates:
            final = 0 if g in ("G4", "G5") else min(final, GATE_BOUNDS[g])

        return CandidateScore(
            id=cid,
            type=CANDIDATE_TYPE[cid],
            verified=VERIFIED_LEDGER.get(cid, False),
            base=base,
            gates=gates,
            final=final,
            reason="; ".join(why),
            runtime_status=self._runtime_status(cid),
        )

    def _codegen_row(self) -> CandidateScore:
        """Option B row (audit 08 §6): gates=[] always, final==base always."""
        s = self.codegen_state
        base = _CODEGEN_BASE[s]
        if s == "S0":
            why = "S0: D(task)=empty, no code-generation requirement"
        elif s == "S2":
            why = "S2: D(task) non-empty and gap(task)=empty, existing " \
                  "candidates can cover the requirement"
        else:
            why = "S3: gap(task)=%s, CodeGen eligibility (Option B, " \
                  "audit 08); Phase 1 returns CODEGEN_PENDING only" \
                  % sorted(self._gap)
        return CandidateScore(
            id="self_code_generation",
            type="codegen",
            verified=False,
            base=base,
            gates=[],
            final=base,
            reason=why,
            runtime_status=self._runtime_status("self_code_generation"),
        )

    def _runtime_status(self, cid: str) -> CandidateRuntimeStatus:
        """Four-state runtime fields (design §2); execution stays with the
        ReactExecutor (Step 4) — matcher only reports importability."""
        if cid == "self_code_generation":
            return CandidateRuntimeStatus(True, True, None, "pending")
        try:
            if CANDIDATE_TYPE[cid] == "skill":
                registered = cid in self.skill_registry.names()
            else:
                registered = cid in self.function_registry.list_ids()
        except Exception:
            registered = False
        return CandidateRuntimeStatus(
            registered,
            registered,
            None if registered else "not registered in runtime registry",
            "pending",
        )
