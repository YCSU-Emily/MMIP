"""EriXNet Phase 7.2 — Image Context Manager.

Resolves "which two images does this task operate on?" for a Phase 7.1
``UnifiedRequest`` and writes the resolved ABSOLUTE paths into a NEW
``UnifiedRequest.known_inputs`` under the exact keys the frozen
Phase 4 agent already consumes (``src/agent.py`` →
``run(task, known_inputs)`` reads ``image1`` / ``image2`` / ``panorama``).

Responsibilities (Phase 7.2 spec §2):

* receive a Phase 7.1 ``UnifiedRequest`` (never modified in place);
* resolve images by strict priority:
    1. ``request.known_inputs`` — explicit ``image1`` / ``image2``;
    2. explicit paths written in ``request.task_text``;
    3. the configured ``input_dir`` (default ``data/input``);
* validate every image (exists, regular file, allowed extension,
  decodable via OpenCV, non-zero dimensions);
* on success return a new ``UnifiedRequest`` whose ``known_inputs``
  contains absolute ``image1`` / ``image2`` plus all pre-existing
  legitimate keys;
* on ambiguity or failure return a structured Phase 7.1
  ``TaskError`` (``E_NO_IMAGE`` / ``E_IMG_NOT_FOUND`` /
  ``E_IMG_FORMAT``) — never a silent fallback, never a guess, never a
  silently-filled second image.

Deliberate non-goals (later phases): no ReActAgent call, no
orchestrator, no formal stitching, no output artifacts, no image
copies, no downloads.

Read-only guarantee: this module only READS images
(``cv2.imread``); it never writes, renames, re-encodes or deletes
anything.

Relative-path rule (documented, spec §9.2): relative paths are
resolved against ``base_dir`` if the manager was constructed with one,
otherwise against the CURRENT WORKING DIRECTORY CAPTURED AT
CONSTRUCTION TIME (not at ``resolve()`` time — the base must be
predictable, so it is fixed once).  ``~`` is expanded.  Every result
is passed through ``Path.resolve()`` so ``known_inputs`` always
carries canonical absolute paths.

Import safety (spec E40–E42): importing this module loads OpenCV
(an existing Phase 2 dependency) and the standard library only — it
does NOT import the audio package, so no Whisper model is ever
loaded, and it creates no files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2

from src.integration.task_state import ErrorCode, TaskError
from src.integration.unified_request import UnifiedRequest

__all__ = [
    "ImageContextManager",
    "ImageContextResult",
    "DEFAULT_INPUT_DIR",
    "DEFAULT_ALLOWED_EXTENSIONS",
]

#: Default image directory (spec §4.4).  Relative to the manager's
#: ``base_dir`` (or the construction-time CWD when no base_dir).
DEFAULT_INPUT_DIR = "data/input"

#: Default accepted extensions (lower-case, with leading dot).
DEFAULT_ALLOWED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

#: Mirrors the frozen Phase 4 rule ``src/agent.py:57 IMAGE_PATH_RE``
#: exactly (same character set, same extensions, case-insensitive).
#: Re-declared here on purpose so this module stays import-light and
#: independent of the agent module (which would drag in the whole
#: tool registry).
IMAGE_PATH_RE = re.compile(
    r"[\w./~\-]+\.(?:png|jpe?g|webp|bmp)", re.IGNORECASE)

#: Stage name used on every error this module produces.  Image-context
#: resolution happens BEFORE the agent plans/executes, i.e. in the
#: planning-preparation window, so all of its failures are reported at
#: stage "planning" (consistent with ERROR_STAGE_DEFAULTS for
#: E_NO_IMAGE; E_IMG_NOT_FOUND / E_IMG_FORMAT get the same stage here
#: because the failure occurs during context resolution, not during
#: agent execution).
_RESOLUTION_STAGE = "planning"


@dataclass
class ImageContextResult:
    """Single, consistent return type of ``ImageContextManager.resolve``.

    Success:
      success=True, request=new UnifiedRequest (never the original),
      image_paths=[abs image1, abs image2], error=None,
      source="known_inputs" | "task_text" | "input_dir".
    Failure:
      success=False, request=None, image_paths=[],
      error=TaskError (Phase 7.1 structured error), source=None
      (diagnostics live in error.details).

    Invariants are enforced in ``__post_init__`` so a success can
    never carry an error or a failure carry a request.
    """

    success: bool
    request: Optional[UnifiedRequest]
    image_paths: List[str] = field(default_factory=list)
    error: Optional[TaskError] = None
    source: Optional[str] = None

    _VALID_SOURCES = ("known_inputs", "task_text", "input_dir")

    def __post_init__(self):
        if not isinstance(self.success, bool):
            raise ValueError("success must be a bool")
        if self.success:
            if not isinstance(self.request, UnifiedRequest):
                raise ValueError(
                    "a successful result must carry a UnifiedRequest")
            if self.error is not None:
                raise ValueError(
                    "a successful result must not carry a TaskError")
            if len(self.image_paths) != 2:
                raise ValueError(
                    "a successful result must carry exactly two paths")
            if self.source not in self._VALID_SOURCES:
                raise ValueError(
                    "success.source must be one of %s, got %r"
                    % (self._VALID_SOURCES, self.source))
            if not all(
                    isinstance(p, str) and Path(p).is_absolute()
                    for p in self.image_paths):
                raise ValueError(
                    "image_paths must be absolute path strings")
        else:
            if self.request is not None:
                raise ValueError(
                    "a failed result must not carry a request")
            if not isinstance(self.error, TaskError):
                raise ValueError(
                    "a failed result must carry a TaskError")
            if self.image_paths:
                raise ValueError(
                    "a failed result must not carry image paths")
            if self.source is not None:
                raise ValueError(
                    "a failed result must not carry a source")

    # Convenience accessors (None on failure).
    @property
    def image1(self) -> Optional[str]:
        return self.image_paths[0] if self.success else None

    @property
    def image2(self) -> Optional[str]:
        return self.image_paths[1] if self.success else None


class ImageContextManager:
    """Resolves the two task images for a UnifiedRequest (spec §5–§9).

    Parameters
    ----------
    input_dir:
        Directory scanned as priority 3.  Default ``"data/input"``.
        Relative values are resolved against ``base_dir``.
        Set to ``None`` to DISABLE the directory fallback entirely
        (a request without explicit images then always fails with
        E_NO_IMAGE instead of scanning a default location).
    allowed_extensions:
        Iterable of extensions (with or without leading dot,
        case-insensitive).  Default: png/jpg/jpeg/webp/bmp.
    base_dir:
        Resolution base for relative paths (from known_inputs or task
        text) and for a relative ``input_dir``.  Default: the current
        working directory, captured at construction time.
    """

    def __init__(self,
                 input_dir: Optional[Any] = DEFAULT_INPUT_DIR,
                 allowed_extensions: Optional[Any] = None,
                 base_dir: Optional[Any] = None):
        self._base = Path(base_dir).resolve() if base_dir is not None \
            else Path.cwd()
        self._input_dir: Optional[Path]
        if input_dir is None:
            self._input_dir = None
        else:
            p = Path(input_dir)
            self._input_dir = p.resolve() if p.is_absolute() \
                else (self._base / p).resolve()

        if allowed_extensions is None:
            exts = DEFAULT_ALLOWED_EXTENSIONS
        else:
            exts = tuple(
                ("." + e.lstrip(".").lower()) if e else ""
                for e in allowed_extensions)
            if not exts or any(not e.startswith(".") for e in exts):
                raise ValueError(
                    "allowed_extensions must be non-empty extension "
                    "strings, got %r" % (allowed_extensions,))
        self._extensions = frozenset(exts)

    # ------------------------------------------------------------- public
    def resolve(self, request: UnifiedRequest) -> ImageContextResult:
        """Resolve image1/image2 for ``request`` (read-only).

        Returns an :class:`ImageContextResult` — ALWAYS this type, on
        both success and failure.  The input request is never mutated.
        """
        if not isinstance(request, UnifiedRequest):
            raise TypeError(
                "resolve() expects a Phase 7.1 UnifiedRequest, got %s"
                % type(request).__name__)

        ki = request.known_inputs  # dict, never mutated below

        # ---- priority 1: explicit known_inputs ------------------------
        if "image1" in ki or "image2" in ki:
            bad = []
            for slot in ("image1", "image2"):
                value = ki.get(slot)
                if not isinstance(value, str) or not value.strip():
                    bad.append(slot)
            if bad:
                return self._failure(
                    ErrorCode.E_IMG_NOT_FOUND,
                    "known_inputs provides only %s; both image1 and "
                    "image2 are required and this module never fills "
                    "the missing image from another source"
                    % (" and ".join(bad),),
                    details={"provided": {
                        s: ki.get(s) for s in ("image1", "image2")
                        if s in ki},
                        "missing_or_invalid": bad,
                        "source_attempted": "known_inputs"},
                )
            try:
                image1 = self._validate_image(ki["image1"], "image1")
                image2 = self._validate_image(ki["image2"], "image2")
            except _ImageResolutionError as exc:
                return self._failure(
                    exc.code, exc.message,
                    details=dict(exc.details,
                                 source_attempted="known_inputs"))
            return self._success(request, ki, image1, image2,
                                 "known_inputs")

        # ---- priority 2: explicit paths in task text -------------------
        raw_paths = IMAGE_PATH_RE.findall(request.task_text)
        unique: "Dict[str, str]" = {}
        for raw in raw_paths:
            resolved = self._to_absolute(raw)
            if resolved not in unique:
                unique[resolved] = raw
        if len(unique) == 2:
            image1_abs, image2_abs = list(unique.keys())
            try:
                image1 = self._validate_image(image1_abs, "task_text path 1")
                image2 = self._validate_image(image2_abs, "task_text path 2")
            except _ImageResolutionError as exc:
                return self._failure(
                    exc.code, exc.message,
                    details=dict(exc.details,
                                 source_attempted="task_text",
                                 explicit_paths=list(
                                     raw_paths)))
            return self._success(request, ki, image1, image2,
                                 "task_text")
        if len(unique) > 2:
            return self._failure(
                ErrorCode.E_NO_IMAGE,
                "Found %d explicit image paths in task text. Exactly 2 "
                "images are required. Please specify image1 and image2 "
                "explicitly." % len(unique),
                details={"source_attempted": "task_text",
                         "explicit_paths": list(unique.values())})
        if len(unique) == 1:
            # One explicit path was given: that is a failed explicit
            # attempt, NOT an invitation to fall back to input_dir
            # (spec §6 priority 2: fewer than two -> explicit error,
            # never an arbitrary pick or silent downgrade).
            return self._failure(
                ErrorCode.E_NO_IMAGE,
                "Only 1 explicit image path found in task text; exactly "
                "2 images are required. Please specify image1 and "
                "image2 explicitly.",
                details={"source_attempted": "task_text",
                         "explicit_paths": list(unique.values())})

        # ---- priority 3: input_dir scan --------------------------------
        if self._input_dir is None:
            return self._failure(
                ErrorCode.E_NO_IMAGE,
                "No images provided (no known_inputs, no explicit path "
                "in task text) and no input_dir is configured.",
                details={"source_attempted": "none"})
        return self._resolve_from_input_dir(request, ki)

    # ---------------------------------------------------------- internals
    def _resolve_from_input_dir(
            self, request: UnifiedRequest,
            ki: Dict[str, Any]) -> ImageContextResult:
        idir = self._input_dir
        if idir is None or not idir.is_dir():
            return self._failure(
                ErrorCode.E_NO_IMAGE,
                "input_dir does not exist: %s" % str(idir),
                details={"source_attempted": "input_dir",
                         "input_dir": str(idir)})

        # Top-level regular files ONLY — no recursion (spec §6 priority 3).
        # Sorting is for STABLE ERROR REPORTING only; with exactly two
        # valid images there is no choice to make.
        candidates = sorted(
            (e for e in idir.iterdir()
             if e.is_file() and e.suffix.lower() in self._extensions),
            key=lambda p: p.name)

        valid: List[str] = []
        rejected: List[str] = []
        for cand in candidates:
            try:
                valid.append(self._validate_image(
                    str(cand), "input_dir entry"))
            except _ImageResolutionError as exc:
                rejected.append("%s (%s: %s)"
                                % (cand.name, exc.code.value,
                                   exc.message))

        if len(valid) == 2:
            return self._success(request, ki, valid[0], valid[1],
                                 "input_dir")
        if len(valid) > 2:
            return self._failure(
                ErrorCode.E_NO_IMAGE,
                "Found %d valid images in input_dir. Exactly 2 images "
                "are required. Please specify image1 and image2 "
                "explicitly." % len(valid),
                details={"source_attempted": "input_dir",
                         "input_dir": str(idir),
                         "valid_images": [Path(p).name for p in valid],
                         "undecodable_images": rejected})
        return self._failure(
            ErrorCode.E_NO_IMAGE,
            "No usable images in input_dir %s (valid count: %d of %d "
            "candidate image files)."
            % (str(idir), len(valid), len(candidates)),
            details={"source_attempted": "input_dir",
                     "input_dir": str(idir),
                     "valid_count": len(valid),
                     "valid_images": [Path(p).name for p in valid],
                     "undecodable_images": rejected})

    def _to_absolute(self, raw: str) -> str:
        """raw path -> canonical absolute path string (no IO)."""
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = self._base / p
        return str(p.resolve())

    def _validate_image(self, raw: str,
                        hint: str) -> str:
        """Validate one candidate; return its absolute path string.

        Raises :class:`_ImageResolutionError` with the correct
        Phase 7.1 ErrorCode.  Read-only: the only image operation is
        ``cv2.imread``.
        """
        if not isinstance(raw, str) or not raw.strip():
            raise _ImageResolutionError(
                ErrorCode.E_IMG_NOT_FOUND,
                "%s: image path is empty" % hint)
        text = raw.strip()
        abs_path = self._to_absolute(text)
        p = Path(abs_path)

        # Extension gate: an explicitly given non-image extension is a
        # format problem, not a "missing image".
        if p.suffix.lower() not in self._extensions:
            raise _ImageResolutionError(
                ErrorCode.E_IMG_FORMAT,
                "%s: unsupported image extension %r for %s "
                "(allowed: %s)"
                % (hint, p.suffix, text,
                   ", ".join(sorted(self._extensions))),
                details={"path": abs_path})

        if not p.exists():
            raise _ImageResolutionError(
                ErrorCode.E_IMG_NOT_FOUND,
                "%s: file does not exist: %s" % (hint, abs_path),
                details={"path": abs_path})
        if not p.is_file():
            raise _ImageResolutionError(
                ErrorCode.E_IMG_NOT_FOUND,
                "%s: not a regular file: %s" % (hint, abs_path),
                details={"path": abs_path})

        image = cv2.imread(abs_path, cv2.IMREAD_COLOR)
        if image is None:
            raise _ImageResolutionError(
                ErrorCode.E_IMG_FORMAT,
                "%s: image cannot be decoded: %s "
                "(cv2.imread returned None)" % (hint, abs_path),
                details={"path": abs_path,
                         "raw_error": "cv2.imread returned None"})
        height, width = image.shape[:2]
        if width <= 0 or height <= 0:
            raise _ImageResolutionError(
                ErrorCode.E_IMG_FORMAT,
                "%s: image has degenerate dimensions %dx%d: %s"
                % (hint, width, height, abs_path),
                details={"path": abs_path, "width": width,
                         "height": height})
        return abs_path

    def _success(self, request: UnifiedRequest,
                 ki: Dict[str, Any], image1: str, image2: str,
                 source: str) -> ImageContextResult:
        """Build a NEW UnifiedRequest (original untouched)."""
        new_ki = dict(ki)  # shallow copy: all other keys preserved
        new_ki["image1"] = image1
        new_ki["image2"] = image2
        resolved_request = replace(request, known_inputs=new_ki)
        return ImageContextResult(
            success=True,
            request=resolved_request,
            image_paths=[image1, image2],
            error=None,
            source=source,
        )

    def _failure(self, code: ErrorCode, message: str,
                 details: Optional[Dict[str, Any]] = None
                 ) -> ImageContextResult:
        err = TaskError(
            code=code,
            message=message,
            stage=_RESOLUTION_STAGE,
            retryable=True,  # user can fix input/directory and re-run
            details=dict(details or {}),
        )
        return ImageContextResult(
            success=False, request=None, image_paths=[], error=err,
            source=None)


class _ImageResolutionError(Exception):
    """Internal: carries the Phase 7.1 error code for one image."""

    def __init__(self, code: ErrorCode, message: str,
                 details: Optional[Dict[str, Any]] = None):
        self.code = code
        self.message = message
        self.details: Dict[str, Any] = dict(details or {})
        super().__init__(message)
