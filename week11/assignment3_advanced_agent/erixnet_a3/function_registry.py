"""Unified Function Registry for the 11 candidate Functions (Phase 2).

8 A2 vision tools (imported read-only from A2) + 3 A2 audio functional
APIs (wrapped by erixnet_a3.function_adapters).

Semantics that the tests assert:
* ``importable`` — the A2 module/function could be imported. Import
  success is NEVER treated as execution success.
* ``verified``   — only becomes True after ``mark_verified`` is called
  with REAL execution evidence produced in this project.
* ``call``       — executes the function and records a normalized result
  with status ∈ {ok, error, refused, HARDWARE_UNAVAILABLE}.
"""

import inspect
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from erixnet_a3 import a2_compat

a2_compat.ensure_a2_path()
a2_compat.ensure_a3_root_on_path()


def _source(path: Path, line: int) -> str:
    rel = path.relative_to(a2_compat.A2_ROOT.parent)
    return "%s:%d" % (rel.as_posix(), line)


@dataclass
class FunctionEntry:
    id: str
    type: str = "function"
    category: str = "vision"            # vision | audio
    source: str = ""                    # <file>:<line> in A2
    description: str = ""
    input_schema: Dict[str, Any] = field(default_factory=dict)
    output_schema: Dict[str, Any] = field(default_factory=dict)
    impl: Optional[Callable] = None     # (args_dict) -> dict
    importable: bool = False
    verified: bool = False              # real execution evidence only
    verification: Optional[Dict[str, Any]] = None


class FunctionRegistry:
    def __init__(self):
        self._entries: Dict[str, FunctionEntry] = {}
        self._build()

    # ------------------------------------------------------------------ build
    def _build(self):
        a2 = a2_compat.A2_ROOT
        specs = [
            self._vision_spec(
                "acquire_photo_pair", a2 / "src/tools/acquisition.py", 124,
                "Acquire exactly two images (local paths or URLs) for stitching.",
                {"sources": "list[2 items: str | {source,name?,license?}]",
                 "output_dir": "str (optional)", "timeout": "int (optional)"},
                {"status": "ok|partial|error", "images": "list[records]",
                 "errors": "list"},
                import_path="src.tools.acquisition", import_name="acquire_photo_pair"),
            self._vision_spec(
                "inspect_image", a2 / "src/tools/inspection.py", 55,
                "Analyze a single image (shape, dtype, channels, stats).",
                {"image": "path | ndarray", "source_path": "str (optional)"},
                {"status": "ok|error", "summary": "dict|null", "error": "str|null"},
                import_path="src.tools.inspection", import_name="inspect_image"),
            self._vision_spec(
                "detect_keypoints", a2 / "src/tools/features.py", 67,
                "Detect ORB keypoints + descriptors on one image.",
                {"image": "path | ndarray", "nfeatures": "int=1500",
                 "scale_factor": "float=1.2", "nlevels": "int=8"},
                {"success": "bool", "keypoints": "list[[x,y,...]]",
                 "descriptors": "list[list]", "keypoint_count": "int"},
                import_path="src.tools.features", import_name="detect_keypoints"),
            self._vision_spec(
                "match_features", a2 / "src/tools/matching.py", 49,
                "Match two descriptor sets (BruteForce + ratio test).",
                {"descriptors1": "list[list]", "descriptors2": "list[list]",
                 "ratio_threshold": "float=0.75"},
                {"success": "bool", "good_matches": "list",
                 "good_match_count": "int", "raw_match_count": "int"},
                import_path="src.tools.matching", import_name="match_features"),
            self._vision_spec(
                "estimate_homography", a2 / "src/tools/homography.py", 51,
                "Estimate 3x3 homography from matched keypoints (RANSAC).",
                {"keypoints1": "list", "keypoints2": "list",
                 "good_matches": "list", "ransac": "bool (optional)"},
                {"success": "bool", "homography_matrix": "3x3",
                 "inlier_count": "int", "inlier_ratio": "float"},
                import_path="src.tools.homography",
                import_name="estimate_homography"),
            self._vision_spec(
                "stitch_images", a2 / "src/tools/stitching.py", 69,
                "Warp + blend two images into a panorama via homography.",
                {"image1": "path|ndarray", "image2": "path|ndarray",
                 "homography": "3x3", "max_canvas_pixels": "int (optional)"},
                {"success": "bool", "panorama": "ndarray|None",
                 "panorama_path": "str|None", "overlap_pixels": "int"},
                import_path="src.tools.stitching", import_name="stitch_images"),
            self._vision_spec(
                "evaluate_stitch", a2 / "src/tools/evaluation.py", 65,
                "Gate-based quality evaluation of a stitch result.",
                {"stitch_result": "dict (F6 output)",
                 "homography_result": "dict (F5, optional)",
                 "matching_result": "dict (F4, optional)"},
                {"success": "bool", "quality_pass": "bool",
                 "metrics": "dict", "warnings": "list"},
                import_path="src.tools.evaluation",
                import_name="evaluate_stitch"),
            self._vision_spec(
                "save_artifacts", a2 / "src/tools/artifacts.py", 140,
                "Persist panorama + visualizations + evaluation JSON (no overwrite).",
                {"panorama": "ndarray|path|dict", "image1": "optional",
                 "image2": "optional", "output_dir": "str", "prefix": "str"},
                {"success": "bool", "saved_files": "list",
                 "panorama_path": "str|None", "error": "str|None"},
                import_path="src.tools.artifacts", import_name="save_artifacts"),
            self._audio_spec(
                "stt_transcribe", a2 / "src/audio/stt/stt_engine.py", 80,
                "Speech-to-text via local faster-whisper (real, offline).",
                {"audio_path": "str | audio_data: ndarray",
                 "sample_rate": "int (with audio_data)", "language": "str (optional)"},
                {"success": "bool", "text": "str", "language": "str|null",
                 "duration": "float", "backend": "str"},
                adapter_name="stt_transcribe"),
            self._audio_spec(
                "tts_synthesize", a2 / "src/audio/tts/tts_engine.py", 97,
                "Text-to-speech via system espeak-ng (real, offline).",
                {"text": "str", "output_dir": "str (optional)",
                 "output_path": "str (optional)", "language": "str (optional)"},
                {"success": "bool", "audio_path": "str|null",
                 "sample_rate": "int|null", "duration": "float", "backend": "str"},
                adapter_name="tts_synthesize"),
            self._audio_spec(
                "audio_record", a2 / "src/audio/audio_io.py", 107,
                "Record N seconds from the microphone. CONSENT REQUIRED: "
                "adapter refuses without consent=True + valid consent_source "
                "and never touches the recorder in that case. Missing hardware "
                "is reported as HARDWARE_UNAVAILABLE.",
                {"consent": "bool (required)",
                 "consent_source": "str, one of [user_explicit, test_consent]",
                 "duration": "int=5", "device": "int (optional)"},
                {"success": "bool", "sample_rate": "int", "duration": "float",
                 "consent_verified": "bool", "recorder_touched": "bool"},
                adapter_name="audio_record"),
        ]
        for s in specs:
            self._entries[s.id] = s

    def _vision_spec(self, fid, src_file, line, desc, in_s, out_s,
                     import_path, import_name):
        entry = FunctionEntry(
            id=fid, type="function", category="vision",
            source=_source(src_file, line), description=desc,
            input_schema=dict(in_s), output_schema=dict(out_s))
        try:
            import importlib
            mod = importlib.import_module(import_path)
            fn = getattr(mod, import_name)
            entry.impl = (lambda a, fn=fn: fn(**a))
            entry.importable = True
        except Exception as e:
            entry.importable = False
            entry.description += " [IMPORT FAILED: %s]" % e
        return entry

    def _audio_spec(self, fid, src_file, line, desc, in_s, out_s,
                    adapter_name):
        entry = FunctionEntry(
            id=fid, type="function", category="audio",
            source=_source(src_file, line), description=desc,
            input_schema=dict(in_s), output_schema=dict(out_s))
        try:
            from erixnet_a3 import function_adapters
            entry.impl = function_adapters.ADAPTERS[adapter_name]
            # import success of the A2 facade classes is checked lazily at
            # first call; here we only verify the adapter module loads.
            entry.importable = True
        except Exception as e:
            entry.importable = False
            entry.description += " [ADAPTER IMPORT FAILED: %s]" % e
        return entry

    # ------------------------------------------------------------------ query
    def list_ids(self) -> List[str]:
        return [e.id for e in self._entries.values()]

    def get(self, fid: str) -> FunctionEntry:
        if fid not in self._entries:
            raise KeyError("unknown function id %r; known: %s"
                           % (fid, self.list_ids()))
        return self._entries[fid]

    def count(self) -> int:
        return len(self._entries)

    # ------------------------------------------------------------------- call
    def call(self, fid: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a function. NEVER fakes success; structured result only."""
        entry = self.get(fid)
        if not entry.importable or entry.impl is None:
            return {"function_id": fid, "status": "error",
                    "result": None,
                    "error": "function not importable; see registry entry"}
        t0 = time.time()
        try:
            raw = entry.impl(args)
            if not isinstance(raw, dict):
                raw = {"value": raw, "status": "ok"}
            status = raw.get("status")
            if status is None:
                # A2 convention split: some tools use "status", most use
                # the boolean "success" — normalize both.
                status = "ok" if raw.get("success") else "error"
            elif raw.get("success") is False and status == "ok":
                status = "error"
            if raw.get("hardware_unavailable"):
                status = "HARDWARE_UNAVAILABLE"
            return {"function_id": fid, "status": status,
                    "result": raw, "error": raw.get("error"),
                    "duration_s": round(time.time() - t0, 4)}
        except Exception as e:
            return {"function_id": fid, "status": "error", "result": None,
                    "error": "%s: %s" % (type(e).__name__, e),
                    "duration_s": round(time.time() - t0, 4)}

    # ------------------------------------------------------------ verification
    def mark_verified(self, fid: str, evidence: Dict[str, Any]) -> None:
        """Set verified=True with REAL execution evidence (never by import)."""
        entry = self.get(fid)
        ev = dict(evidence)
        ev.setdefault("method", "real_execution")
        entry.verification = ev
        entry.verified = True

    # ----------------------------------------------------------------- export
    def snapshot(self) -> List[Dict[str, Any]]:
        out = []
        for e in self._entries.values():
            out.append({
                "id": e.id, "type": e.type, "category": e.category,
                "source": e.source, "description": e.description,
                "input_schema": e.input_schema,
                "output_schema": e.output_schema,
                "importable": e.importable,
                "verified": e.verified,
                "verification": e.verification,
            })
        return out


_REGISTRY = None


def get_registry() -> FunctionRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = FunctionRegistry()
    return _REGISTRY
