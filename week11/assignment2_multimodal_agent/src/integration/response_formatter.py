"""EriXNet Phase 7.5 — Voice Response Formatter (integration layer).

Turns the REAL return data of the Phase 7.3 ``EriXNetOrchestrator``
(a Phase 7.1 ``OrchestratorResult``) — plus the voice-pipeline stage
outcomes (STT failure, cancellation, TTS failure) — into short,
natural, READABLE user-facing text for voice playback.

Why a new formatter (the Phase 6 ``src.audio.response_formatter``
already exists and is FROZEN): the Phase 6 formatter only understands
agent result dicts.  It cannot express the cases where the agent was
never reached (STT / recording / WAV failure, image resolution
failure) or the task was cancelled — exactly the cases a voice
gateway must speak.  This module never modifies the Phase 6 formatter,
the agent output structure, or any frozen file.

Hard rules (Phase 7.5 spec §四 功能 6):
* Input is the orchestrator's REAL result — no assumption that the
  task succeeded.  Every claim in the text is backed by a field that
  actually exists in the result.
* Success and failure are never conflated: a failed task can never
  produce a "完成/成功" sentence, and a task that succeeded (even with
  a failed TTS stage) is never called a failure.
* Tracebacks, absolute paths and internal detail are never read
  aloud: the speech version is cleaned (first line, path tokens
  masked); the full text keeps the verbatim error for human readers.
* STT / WAV / recording failures produce a clear "cannot understand
  you" style message and NEVER an agent-style success sentence.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from src.integration.task_state import ErrorCode, TaskError

__all__ = ["VoiceResponseFormatter"]

_TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):.*",
                           re.DOTALL)
_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:)?(?:/[\w.\-]+)+/?")
_SPEECH_MAX = 100


def _clean_for_speech(error: Any) -> str:
    """First-line, traceback-free, path-masked error text for speech.

    Absolute/relative file paths are replaced by a neutral token so the
    TTS never reads internal paths aloud.  The RAW error is kept by the
    caller in ``full_text`` — nothing is lost.
    """
    if error is None:
        return ""
    s = str(error)
    s = _TRACEBACK_RE.sub("", s).strip()
    line = ""
    for cand in s.splitlines():
        cand = cand.strip()
        if cand:
            line = cand
            break
    if not line:
        return "未知錯誤"
    line = _ABS_PATH_RE.sub("（檔案路徑）", line)
    line = line.replace("（檔案路徑）（檔案路徑）", "（檔案路徑）")
    if len(line) > _SPEECH_MAX:
        line = line[:_SPEECH_MAX - 1] + "…"
    return line


def _artifact_paths(artifacts: Any) -> List[str]:
    """Extract artifact path strings (same convention as Phase 6)."""
    out: List[str] = []
    if isinstance(artifacts, (list, tuple)):
        for a in artifacts:
            if isinstance(a, str):
                out.append(a)
            elif isinstance(a, dict) and isinstance(a.get("path"), str):
                out.append(a["path"])
    return out


def _short_name(path: str) -> str:
    """Speech-safe artifact name: last path component only."""
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


class VoiceResponseFormatter:
    """Formats voice-pipeline outcomes into user-facing text.

    ``format()`` returns::

        {
          "case":        "task_success" | "task_failed" | "no_image" |
                         "image_format" | "stitch_failed" |
                         "evaluation_failed" | "stt_failed" |
                         "input_failed" | "cancelled" | "no_result",
          "success":     bool,       # did the IMAGE TASK succeed
          "speech_text": str,        # what the TTS should read
          "full_text":   str,        # verbatim version (paths intact)
          "paths":       [str],      # artifact paths, verbatim
        }

    Precedence: cancelled > stt/input failure > orchestrator result
    > (tts_error only annotates a result, it never flips ``success``).
    """

    # ------------------------------------------------------------- format
    def format(self,
               orchestrator_result: Optional[Any] = None,
               stt_error: Optional[TaskError] = None,
               input_error: Optional[TaskError] = None,
               cancelled: bool = False,
               tts_error: Optional[TaskError] = None,
               request: Optional[Any] = None) -> Dict[str, Any]:
        base: Dict[str, Any] = {
            "case": "no_result", "success": False, "speech_text": "",
            "full_text": "", "paths": [],
        }

        if cancelled:
            base.update(case="cancelled",
                        speech_text="任務已取消。",
                        full_text="任務已取消。")
            return base

        pre_error = input_error or stt_error
        if pre_error is not None:
            return self._pre_agent_failure(base, pre_error)

        if orchestrator_result is None:
            base.update(full_text="沒有收到任務執行結果。",
                        speech_text="任務沒有產生結果，請再試一次。")
            return base

        success = bool(orchestrator_result.success)
        error: Optional[TaskError] = orchestrator_result.error
        trace = orchestrator_result.agent_result
        final_answer = ""
        artifacts: List[str] = []
        if isinstance(trace, dict):
            fa = trace.get("final_answer")
            if isinstance(fa, str):
                final_answer = fa.strip()
            artifacts = _artifact_paths(trace.get("artifacts"))

        # ------------------------------------------------- task succeeded
        if success:
            speech_parts = ["影像處理任務已完成。"]
            if final_answer:
                speech_parts.insert(0, _clean_for_speech(
                    final_answer) + " ")
            panorama = [p for p in artifacts
                        if p.rsplit(".", 1)[-1].lower() in ("png", "jpg",
                                                            "jpeg")]
            if panorama:
                speech_parts.append("輸出檔案為 %s。" % _short_name(
                    panorama[0]))
            speech = "".join(speech_parts)
            full_lines = []
            if final_answer:
                full_lines.append(final_answer)
            full_lines.append("任務狀態：成功")
            for p in artifacts:
                full_lines.append("產物：%s" % p)
            if tts_error is not None:
                full_lines.append("語音合成失敗（文字結果不受影響）：%s"
                                   % str(tts_error.message))
            base.update(case="task_success", success=True,
                        speech_text=speech.strip(),
                        full_text="\n".join(full_lines),
                        paths=list(artifacts))
            return base

        # ------------------------------------------------ task failed
        code = error.code if error is not None else None
        detail = _clean_for_speech(
            error.message if error is not None else None)

        if code in (ErrorCode.E_NO_IMAGE, ErrorCode.E_IMG_NOT_FOUND):
            case = "no_image"
            lead = "找不到可以處理的圖片。"
            if code is ErrorCode.E_IMG_NOT_FOUND:
                lead = "指定的圖片找不到。"
        elif code is ErrorCode.E_IMG_FORMAT:
            case = "image_format"
            lead = "圖片格式無法解析。"
        elif code is ErrorCode.E_STITCH_FAIL:
            case = "stitch_failed"
            lead = "圖片拼接失敗。"
        elif code is ErrorCode.E_EVAL_FAIL:
            case = "evaluation_failed"
            lead = "拼接品質評估失敗。"
        elif code is ErrorCode.E_MATCH_FAIL:
            case = "task_failed"
            lead = "圖片特徵匹配失敗。"
        elif code is ErrorCode.E_HOMO_FAIL:
            case = "task_failed"
            lead = "透視變換計算失敗。"
        elif code is ErrorCode.E_SAVE_FAIL:
            case = "task_failed"
            lead = "結果儲存失敗。"
        else:
            case = "task_failed"
            lead = "任務執行失敗。"

        speech = lead + (" " + detail if detail else "")
        full_lines = ["任務狀態：失敗"]
        if error is not None:
            full_lines.append("錯誤碼：%s" % (code.value if code is not None
                                             else "unknown"))
            full_lines.append("錯誤：%s" % error.message)
        if final_answer:
            full_lines.append("Agent 回覆：%s" % final_answer)
        for p in artifacts:
            full_lines.append("產物：%s" % p)

        base.update(case=case, success=False,
                    speech_text=speech.strip(),
                    full_text="\n".join(full_lines),
                    paths=list(artifacts))
        return base

    # --------------------------------------------------------- pre-agent
    def _pre_agent_failure(self, base: Dict[str, Any],
                           err: TaskError) -> Dict[str, Any]:
        """STT / WAV-load / recording failure — the agent never ran."""
        code = err.code
        if code in (ErrorCode.E_STT_EMPTY,):
            lead = "沒有辨識到任何語音內容，請再說一次。"
            case = "stt_failed"
        elif code in (ErrorCode.E_STT_FAIL,):
            lead = "語音辨識失敗。"
            case = "stt_failed"
        elif code is ErrorCode.E_WAV_LOAD:
            lead = "語音輸入檔案無法讀取。"
            case = "input_failed"
        elif code is ErrorCode.E_REC_FAIL:
            lead = "麥克風錄音失敗。"
            case = "input_failed"
        else:
            lead = "語音輸入處理失敗。"
            case = "stt_failed"

        detail = _clean_for_speech(err.message)
        speech = lead + (" " + detail if detail else "")
        full_lines = ["任務狀態：未完成（影像 Agent 未執行）",
                      "錯誤碼：%s" % code.value,
                      "錯誤：%s" % err.message]
        base.update(case=case, success=False,
                    speech_text=speech.strip(),
                    full_text="\n".join(full_lines), paths=[])
        return base
