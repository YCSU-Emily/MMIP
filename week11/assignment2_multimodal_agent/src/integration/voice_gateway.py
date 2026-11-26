"""EriXNet Phase 7.5 — Voice Integration Gateway (integration layer).

Wires the FROZEN Phase 6 voice stack to the FROZEN Phase 7.1–7.4
integration modules so that a spoken request drives the existing image
agent and the real execution result comes back as spoken reply text:

    microphone / WAV
        |  AudioIO.record / AudioIO.load            (Phase 6, frozen)
        v
    STTEngine.transcribe                           (Phase 6, frozen)
        |  unified STT dict
        v
    UnifiedRequest.from_voice(_file) /
    voice_file_request                             (Phase 7.1, frozen)
        |  verbatim task_text, recognized_text, language, input_file
        v
    EriXNetOrchestrator.run                        (Phase 7.3, frozen)
        |  agent -> LoggingToolRegistry -> ValidatingCachedToolRegistry
        |  -> CachedToolRegistry -> ToolRegistry   (DI, spec §四 功能 5)
        v
    VoiceResponseFormatter.format                  (Phase 7.5, new)
        v
    TTSEngine.synthesize (language-matched)        (Phase 6, frozen)
        v
    VoiceTaskResult  (task_success / stt_success / tts_success)

Hard rules (Phase 7.5 spec):
* No second STT/TTS is implemented — only the frozen Phase 6 engines.
* STT failure NEVER reaches the agent (structured error, state
  machine -> FAILED).
* The gateway never bypasses the orchestrator (no direct agent call).
* TTS failure never flips a successful image task (E_TTS_FAIL enters
  COMPLETED per the Phase 7.1 error-stage table).
* State management (spec §五): the gateway owns the PRE-stage machine
  (RECEIVED -> TRANSCRIBING -> PLANNING) and, after the orchestrator
  returns, mirrors its terminal outcome on the SAME machine
  (PLANNING -> EXECUTING -> COMPLETED, or PLANNING -> FAILED).  All
  transitions are legal per the frozen TaskStateMachine table; the
  gateway's terminal state always equals the orchestrator's.
* Cancellation: an optional ``threading.Event`` is polled at stage
  boundaries; if set, the machine goes to CANCELLED (legal from any
  non-terminal state) and the agent is not called (or the TTS is
  skipped if the task already completed).
* The gateway is pure dependency injection: importing this module and
  constructing a gateway load no models, touch no hardware, and create
  no files.  The formal wiring factory ``build_voice_gateway``
  constructs the real stack for production use.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.integration.task_state import (
    ErrorCode,
    TaskError,
    TaskState,
    TaskStateMachine,
)
from src.integration.unified_request import (
    RequestBuildError,
    UnifiedRequest,
    voice_file_request,
)

__all__ = ["VoiceTaskResult", "VoiceGateway",
           "make_default_tts_factory", "build_voice_gateway"]


# --------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------
@dataclass
class VoiceTaskResult:
    """Unified result of one voice/text task (success AND failure).

    The three success axes are DELIBERATELY separate (spec §四 功能 8):
      * ``task_success`` — the IMAGE task (orchestrator) succeeded.
      * ``stt_success``  — the voice-recognition stage succeeded (for
        pure text tasks no STT ran, so this is True with
        ``metadata["stt"] == "skipped"``).
      * ``tts_success``  — the spoken reply was synthesized.
    Example (spec): image stitch succeeded but TTS failed ->
    ``task_success=True, tts_success=False, error.code=E_TTS_FAIL``.

    ``error`` is None only when every stage that ran succeeded (or the
    task was cancelled: ``cancelled=True, error=None``).
    """

    request: Optional[UnifiedRequest]
    transcription: Optional[str]
    language: Optional[str]
    orchestrator_result: Optional[Any]
    response_text: str
    speech_text: str
    audio_output_path: Optional[str]
    task_success: bool
    stt_success: bool
    tts_success: bool
    cancelled: bool
    error: Optional[TaskError]
    final_state: str
    state_history: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        for name in ("task_success", "stt_success", "tts_success",
                     "cancelled"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError("%s must be a bool" % name)
        if not isinstance(self.final_state, str) or not self.final_state:
            raise ValueError("final_state must be a non-empty string")
        if self.task_success and self.error is not None \
                and self.error.code is not ErrorCode.E_TTS_FAIL:
            raise ValueError("a successful task may only carry a TTS-stage "
                             "error, got %s" % self.error.code)
        if self.cancelled and self.task_success:
            raise ValueError("a cancelled task cannot be successful")


# --------------------------------------------------------------------------
# TTS factory (language-matched engines, lazily built)
# --------------------------------------------------------------------------
def _map_tts_language(language: Optional[str],
                      default_language: str) -> str:
    """Map a recognized STT language to a TTS language this stack
    actually speaks (espeak: zh/cmn + en).  Unknown/None -> default.
    Never raises for odd language codes (honest fallback)."""
    if isinstance(language, str):
        lang = language.strip().lower()
        if lang.startswith("zh") or "cmn" in lang:
            return "zh"
        if lang.startswith("en"):
            return "en"
    return default_language


def make_default_tts_factory(backend: str = "espeak",
                             output_dir: str = "outputs/audio",
                             default_language: str = "zh") -> Callable:
    """Factory: language -> TTSEngine, with per-language caching.

    The frozen EspeakTTS raises for unsupported languages at
    CONSTRUCTION, so engines are built lazily per language (no process
    is spawned by construction).
    """
    cache: Dict[str, Any] = {}

    def factory(language: str):
        lang = _map_tts_language(language, default_language)
        engine = cache.get(lang)
        if engine is None:
            from src.audio.tts.tts_engine import TTSEngine
            engine = TTSEngine(backend=backend, language=lang,
                               output_dir=output_dir)
            cache[lang] = engine
        return engine

    return factory


# --------------------------------------------------------------------------
# Gateway
# --------------------------------------------------------------------------
class VoiceGateway:
    """Voice entry point for the EriXNet image agent.

    Parameters (all dependency-injected — no construction side effects):
      * ``orchestrator``    — the frozen Phase 7.3 ``EriXNetOrchestrator``
        (duck type: must provide ``run(request)``).
      * ``audio_io``        — Phase 6 ``AudioIO`` (default: a fresh
        ``AudioIO()`` — the constructor stores settings only).
      * ``stt_engine``      — Phase 6 ``STTEngine`` (default: lazy
        real whisper engine; the MODEL loads only on first transcribe).
      * ``tts_factory``     — callable language -> TTS engine
        (default: ``make_default_tts_factory()``).
      * ``response_formatter`` — Phase 7.5 ``VoiceResponseFormatter``.
      * ``task_logger``     — optional object with ``log_event``
        (the Phase 7.3 ``TaskLogger`` has it).  Gateway stage
        transitions are logged as ``voice_stage`` events; None = no
        gateway-level logging.
      * ``default_language`` — TTS fallback language ("zh").
    """

    def __init__(self, orchestrator: Any,
                 audio_io: Optional[Any] = None,
                 stt_engine: Optional[Any] = None,
                 tts_factory: Optional[Callable] = None,
                 response_formatter: Optional[Any] = None,
                 task_logger: Optional[Any] = None,
                 default_language: str = "zh"):
        if not hasattr(orchestrator, "run"):
            raise ValueError("orchestrator must provide run(request)")
        if tts_factory is None:
            tts_factory = make_default_tts_factory(
                default_language=default_language)
        if response_formatter is None:
            from src.integration.response_formatter import (
                VoiceResponseFormatter)
            response_formatter = VoiceResponseFormatter()
        self._orchestrator = orchestrator
        self._audio_io = audio_io
        self._stt = stt_engine
        self._tts_factory = tts_factory
        self._formatter = response_formatter
        self._logger = task_logger
        self._default_language = default_language

    # --------------------------------------------------- public entrypoints
    def process_text(self, task_text: str,
                     known_inputs: Optional[Dict[str, Any]] = None,
                     metadata: Optional[Dict[str, Any]] = None,
                     task_id: Optional[str] = None,
                     cancel_event: Optional[threading.Event] = None
                     ) -> VoiceTaskResult:
        """Pure-text task (no STT stage — the machine skips
        TRANSCRIBING, which the frozen state table allows)."""
        request = UnifiedRequest.from_text(
            task_text, known_inputs=known_inputs, metadata=metadata,
            task_id=task_id)
        machine = TaskStateMachine()
        machine.transition(TaskState.RECEIVED,
                           reason="text task received")
        self._log_stage(machine, request.task_id, "received")
        return self._run(request, machine, stt_success=True,
                         stt_note="skipped", cancel_event=cancel_event)

    def process_voice_file(self, input_file: str,
                           known_inputs: Optional[Dict[str, Any]] = None,
                           metadata: Optional[Dict[str, Any]] = None,
                           task_id: Optional[str] = None,
                           language: Optional[str] = None,
                           cancel_event: Optional[threading.Event] = None
                           ) -> VoiceTaskResult:
        """WAV-file voice task: load (Phase 6 AudioIO) -> STT -> request
        -> orchestrator.  Missing/undecodable file is a structured
        E_WAV_LOAD failure — the agent is never called."""
        machine = TaskStateMachine()
        machine.transition(TaskState.RECEIVED,
                           reason="voice_file task received")
        self._log_stage(machine, None, "received")
        machine.transition(TaskState.TRANSCRIBING,
                           reason="WAV load + STT started")
        self._log_stage(machine, None, "transcribing")
        if self._cancelled(cancel_event):
            return self._cancel_result(machine, None, cancel_event)
        try:
            request = voice_file_request(
                input_file, self._audio_io_or_default(),
                self._stt_or_default(), language=language,
                known_inputs=known_inputs, metadata=metadata,
                task_id=task_id)
        except RequestBuildError as e:
            return self._pre_agent_failure(machine, request=None,
                                           task_error=e.task_error)
        except Exception as exc:  # a crashing STT engine is structured, not fatal
            return self._pre_agent_failure(
                machine, request=None,
                task_error=TaskError(
                    code=ErrorCode.E_STT_FAIL,
                    message="STT engine raised an exception: %s"
                            % type(exc).__name__,
                    stage="transcribing", retryable=False,
                    details={"raw_error": "%s: %s"
                             % (type(exc).__name__, exc)}))
        return self._run(request, machine, stt_success=True,
                         stt_note="ok", cancel_event=cancel_event)

    def process_microphone(self, duration: float = 5.0,
                           device: Optional[int] = None,
                           known_inputs: Optional[Dict[str, Any]] = None,
                           metadata: Optional[Dict[str, Any]] = None,
                           task_id: Optional[str] = None,
                           language: Optional[str] = None,
                           target_sample_rate: Optional[int] = None,
                           cancel_event: Optional[threading.Event] = None
                           ) -> VoiceTaskResult:
        """Live-microphone voice task: record (Phase 6 AudioIO) -> STT
        -> request -> orchestrator.  A missing/unusable microphone is
        a structured E_REC_FAIL failure (never a crash)."""
        machine = TaskStateMachine()
        machine.transition(TaskState.RECEIVED,
                           reason="microphone task received")
        self._log_stage(machine, None, "received")
        machine.transition(TaskState.TRANSCRIBING,
                           reason="recording + STT started")
        self._log_stage(machine, None, "transcribing")
        if self._cancelled(cancel_event):
            return self._cancel_result(machine, None, cancel_event)

        rec = self._audio_io_or_default().record(
            duration=duration, device=device,
            target_sample_rate=target_sample_rate)
        if not isinstance(rec, dict) or not rec.get("success"):
            reason = (rec.get("error") if isinstance(rec, dict) else None) \
                or "recording returned an invalid result"
            return self._pre_agent_failure(
                machine, request=None,
                task_error=TaskError(
                    code=ErrorCode.E_REC_FAIL,
                    message="microphone recording failed: %s" % reason,
                    stage="recording", retryable=True,
                    details={"raw_error": str(reason)}))

        try:
            stt_result = self._stt_or_default().transcribe(
                rec["samples"], rec["sample_rate"], language=language)
        except Exception as exc:  # a crashing engine is a structured STT fail
            return self._pre_agent_failure(
                machine, request=None,
                task_error=TaskError(
                    code=ErrorCode.E_STT_FAIL,
                    message="STT engine raised an exception: %s"
                            % type(exc).__name__,
                    stage="transcribing", retryable=False,
                    details={"raw_error": "%s: %s"
                             % (type(exc).__name__, exc)}))
        try:
            request = UnifiedRequest.from_voice(
                stt_result, known_inputs=known_inputs, metadata=metadata,
                task_id=task_id)
        except RequestBuildError as e:
            return self._pre_agent_failure(machine, request=None,
                                           task_error=e.task_error)
        # keep the honest recording diagnostics on the request
        request.metadata["recording"] = {
            "duration": rec.get("duration"),
            "native_sample_rate": rec.get("native_sample_rate"),
            "sample_rate": rec.get("sample_rate"),
            "resampled": bool(rec.get("resampled", False)),
        }
        return self._run(request, machine, stt_success=True, stt_note="ok",
                         cancel_event=cancel_event)

    # ------------------------------------------------------------- core run
    def _run(self, request: UnifiedRequest, machine: TaskStateMachine,
             stt_success: bool, stt_note: str,
             cancel_event: Optional[threading.Event]
             ) -> VoiceTaskResult:
        task_id = request.task_id
        machine.transition(
            TaskState.PLANNING,
            reason="request ready (source=%s); handing to orchestrator"
                   % request.source)
        self._log_stage(machine, task_id, "planning")
        if self._cancelled(cancel_event):
            return self._cancel_result(machine, request, cancel_event)

        orch_result = self._orchestrator.run(request)

        if bool(orch_result.success):
            machine.transition(TaskState.EXECUTING,
                               reason="agent execution ran (orchestrator "
                                      "stages acknowledged)")
            self._log_stage(machine, task_id, "executing")
            machine.transition(TaskState.COMPLETED,
                               reason="orchestrator reports success")
            self._log_stage(machine, task_id, "completed")
        else:
            machine.transition(
                TaskState.FAILED,
                reason="orchestrator reports failure: %s"
                       % (orch_result.error.code.value
                          if orch_result.error else "unknown"))
            self._log_stage(machine, task_id, "failed")

        formatted = self._formatter.format(
            orchestrator_result=orch_result, request=request)

        # TTS: language matched to the recognized language; a TTS
        # failure NEVER flips the task outcome (spec §四 功能 7).
        tts_success, audio_path, tts_error = self._speak(
            formatted["speech_text"], request.language)
        if tts_error is not None:
            formatted = self._formatter.format(
                orchestrator_result=orch_result, request=request,
                tts_error=tts_error)

        error = orch_result.error
        if error is None and tts_error is not None:
            error = tts_error  # the only error a successful task may carry
        metadata: Dict[str, Any] = {
            "stt": stt_note,
            "tts": {
                "success": tts_success,
                "audio_path": audio_path,
                "language_used": None,
            },
            "formatted_case": formatted["case"],
        }
        return VoiceTaskResult(
            request=request,
            transcription=request.recognized_text,
            language=request.language,
            orchestrator_result=orch_result,
            response_text=formatted["full_text"],
            speech_text=formatted["speech_text"],
            audio_output_path=audio_path,
            task_success=bool(orch_result.success),
            stt_success=stt_success,
            tts_success=tts_success,
            cancelled=False,
            error=error,
            final_state=machine.current_state.value,
            state_history=[dict(e) for e in machine.history],
            metadata=metadata)

    # ----------------------------------------------------------- pre-agent
    def _pre_agent_failure(self, machine: TaskStateMachine,
                           request: Optional[UnifiedRequest],
                           task_error: TaskError) -> VoiceTaskResult:
        """STT / WAV / recording failure: agent NEVER called."""
        task_id = request.task_id if request is not None else None
        machine.transition(TaskState.FAILED, reason=task_error.message)
        self._log_stage(machine, task_id, "failed")
        formatted = self._formatter.format(
            stt_error=task_error, input_error=task_error)
        metadata = {
            "stt": "failed",
            "stt_error": task_error.to_dict(),
            "tts": {"success": False, "audio_path": None,
                    "language_used": None},
            "formatted_case": formatted["case"],
        }
        return VoiceTaskResult(
            request=request,
            transcription=request.recognized_text if request else None,
            language=request.language if request else None,
            orchestrator_result=None,
            response_text=formatted["full_text"],
            speech_text=formatted["speech_text"],
            audio_output_path=None,
            task_success=False,
            stt_success=False,
            tts_success=False,
            cancelled=False,
            error=task_error,
            final_state=machine.current_state.value,
            state_history=[dict(e) for e in machine.history],
            metadata=metadata)

    def _cancel_result(self, machine: TaskStateMachine,
                       request: Optional[UnifiedRequest],
                       cancel_event: Optional[threading.Event]
                       ) -> VoiceTaskResult:
        task_id = request.task_id if request is not None else None
        # legal from any non-terminal state (RECEIVED/TRANSCRIBING/PLANNING)
        if not machine.is_terminal:
            machine.transition(TaskState.CANCELLED,
                               reason="cancel_event set at stage boundary")
        self._log_stage(machine, task_id, "cancelled")
        formatted = self._formatter.format(cancelled=True, request=request)
        return VoiceTaskResult(
            request=request,
            transcription=request.recognized_text if request else None,
            language=request.language if request else None,
            orchestrator_result=None,
            response_text=formatted["full_text"],
            speech_text=formatted["speech_text"],
            audio_output_path=None,
            task_success=False,
            stt_success=False,
            tts_success=False,
            cancelled=True,
            error=None,
            final_state=machine.current_state.value,
            state_history=[dict(e) for e in machine.history],
            metadata={"stt": "cancelled",
                      "tts": {"success": False, "audio_path": None,
                              "language_used": None},
                      "note": "TTS skipped for a cancelled task"})

    # --------------------------------------------------------------- TTS
    def _speak(self, text: str,
               language: Optional[str]) -> Tuple[bool, Optional[str],
                                                 Optional[TaskError]]:
        lang = _map_tts_language(language, self._default_language)
        try:
            engine = self._tts_factory(lang)
            result = engine.synthesize(text)
        except Exception as exc:  # programmer errors + missing binary
            return False, None, TaskError(
                code=ErrorCode.E_TTS_FAIL,
                message="TTS engine failed: %s" % type(exc).__name__,
                stage="saving", retryable=True,
                details={"raw_error": "%s: %s" % (type(exc).__name__, exc),
                         "language": lang})
        if not isinstance(result, dict) or not result.get("success"):
            reason = result.get("error") if isinstance(result, dict) else None
            return False, None, TaskError(
                code=ErrorCode.E_TTS_FAIL,
                message="TTS synthesis failed: %s"
                        % (reason or "unknown error"),
                stage="saving", retryable=True,
                details={"raw_error": str(reason), "language": lang})
        return True, str(result.get("audio_path")), None

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _cancelled(cancel_event: Optional[threading.Event]) -> bool:
        return cancel_event is not None and cancel_event.is_set()

    def _audio_io_or_default(self):
        if self._audio_io is None:
            from src.audio.audio_io import AudioIO
            self._audio_io = AudioIO()
        return self._audio_io

    def _stt_or_default(self):
        if self._stt is None:
            from src.audio.stt.stt_engine import STTEngine
            # lazy: construction stores settings only; the whisper model
            # loads on the FIRST transcribe (CPU int8, offline cache)
            self._stt = STTEngine(backend="whisper", language=None,  # type: ignore[arg-type]  # None = whisper auto-detect (runtime-verified in Phase 6)
                                  model_size="small")
        return self._stt

    def _log_stage(self, machine: TaskStateMachine, task_id: Optional[str],
                   label: str) -> None:
        """Best-effort gateway-stage logging via TaskLogger.log_event.

        Never raises: observability must not change task behavior.
        """
        if self._logger is None or task_id is None:
            return
        entry = machine.history[-1] if machine.history else {}
        try:
            self._logger.log_event(
                task_id, "voice_stage",
                {"stage": label,
                 "state": machine.current_state.value,
                 "transition": dict(entry)})
        except Exception:  # noqa: BLE001 — logging is best-effort
            pass


# --------------------------------------------------------------------------
# Formal wiring factory (spec §四 功能 5: the real entry point uses the
# full registry chain — the adapters are not test-only)
# --------------------------------------------------------------------------
def build_voice_gateway(*,
                        base_dir: Optional[str] = None,
                        input_dir: Optional[str] = None,
                        log_dir: str = "outputs/logs",
                        cache_dir: str = "cache_data",
                        work_dir: Optional[str] = None,
                        tts_output_dir: str = "outputs/audio",
                        stt_backend: str = "whisper",
                        stt_model_size: str = "small",
                        stt_language: Optional[str] = None,
                        tts_backend: str = "espeak",
                        default_language: str = "zh",
                        cached_tools: Optional[Any] = None) -> VoiceGateway:
    """Build the fully wired, production voice gateway.

    Registry order (verified against the frozen constructors):

        ReActAgent(registry=
            LoggingToolRegistry(                    # Phase 7.3
                ValidatingCachedToolRegistry(       # Phase 7.4
                    CachedToolRegistry(             # Phase 5
                        ToolRegistry(),             # Phase 3
                        CacheManager(cache_dir)))))

    ``stt_language=None`` keeps whisper AUTO-DETECTION (zh + en);
    pass "zh"/"en" to pin it.
    """
    import tempfile
    from pathlib import Path

    from src.audio.audio_io import AudioIO
    from src.audio.stt.stt_engine import STTEngine
    from src.cache.cache_manager import CacheManager
    from src.cache.cache_executor import CachedToolRegistry
    from src.integration.image_context import ImageContextManager
    from src.integration.orchestrator import (
        EriXNetOrchestrator,
        LoggingToolRegistry,
    )
    from src.integration.task_logger import TaskLogger
    from src.integration.cache_validation import (
        ValidatingCachedToolRegistry,
    )
    from src.agent import ReActAgent
    from src.tool_registry import ToolRegistry

    base = Path(base_dir).resolve() if base_dir is not None else Path.cwd()

    # ---- registry chain (Phase 3 -> 5 -> 7.4 -> 7.3) --------------------
    tool_registry = ToolRegistry()
    cache_manager = CacheManager(cache_dir=str(base / cache_dir))
    cached = CachedToolRegistry(tool_registry, cache_manager,
                                cached_tools=cached_tools)
    validating = ValidatingCachedToolRegistry(cached, base_dir=str(base))
    logger = TaskLogger(log_dir)
    logging_registry = LoggingToolRegistry(validating, logger)

    # ---- agent + image context + orchestrator ---------------------------
    agent = ReActAgent(registry=logging_registry,
                       work_dir=work_dir or tempfile.mkdtemp(
                           prefix="erixnet_voice_"))
    icm = ImageContextManager(input_dir=input_dir, base_dir=str(base))
    orchestrator = EriXNetOrchestrator(agent, icm, logger)

    # ---- voice stack ------------------------------------------------------
    stt = STTEngine(backend=stt_backend,
                    language=stt_language,  # type: ignore[arg-type]  # None = auto-detect
                    model_size=stt_model_size)
    tts_factory = make_default_tts_factory(
        backend=tts_backend, output_dir=tts_output_dir,
        default_language=default_language)

    return VoiceGateway(
        orchestrator,
        audio_io=AudioIO(),
        stt_engine=stt,
        tts_factory=tts_factory,
        task_logger=logger,
        default_language=default_language)
