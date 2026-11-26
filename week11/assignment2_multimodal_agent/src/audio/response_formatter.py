"""EriXNet Phase 6 — Response Formatter.

Turns an Agent result/trace into short, natural, READABLE speech text.

Hard rules (spec §八):
* The original Agent result is NEVER modified — the formatter only reads.
* Success and failure are never conflated: a failed task can never produce
  a "完成/成功" sentence.
* No invented status: each claim in the speech text must be backed by a
  field actually present in the result.
* File paths are shortened in the speech version but preserved VERBATIM in
  the structured output.
* Tracebacks and internal technical detail are never read aloud.
"""

import re

_TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):.*",
                           re.DOTALL)
_CODE_RE = re.compile(r"[A-Za-z0-9_./\\-]+\.(py|json|log|png)\b.*",
                      re.DOTALL)


def _clean_error(error):
    """Short, human-readable failure reason — never a traceback."""
    if error is None:
        return "未知錯誤"
    s = str(error)
    s = _TRACEBACK_RE.sub("", s).strip()
    # keep only the first line of whatever remains
    for line in s.splitlines():
        line = line.strip()
        if line:
            if len(line) > 80:
                line = line[:77] + "…"
            return line
    return "未知錯誤"


def _shorten_path(path):
    """Speech-friendly path: last two components max."""
    parts = [p for p in str(path).replace("\\", "/").split("/") if p]
    return "/".join(parts[-2:]) if len(parts) > 2 else (parts[-1] if parts
                                                        else path)


class ResponseFormatter:
    """Formats Agent results for voice playback."""

    def format(self, agent_result):
        """Args:
            agent_result: the ReActAgent trace dict (Phase 4 shape) OR a
                simple {"success": bool, "final_answer": str, "artifacts":
                [...], "error": str|None} dict. Read-only.

        Returns:
            {
              "success": bool,          # did the TASK succeed
              "speech_text": str,       # short, readable, no tech detail
              "full_text": str,         # full text version (paths intact)
              "paths": [str, ...],      # every artifact path, verbatim
              "original": <agent_result>  # untouched reference
            }
        """
        if not isinstance(agent_result, dict):
            return {"success": False,
                    "speech_text": "無法解讀 Agent 結果，請查看文字報告。",
                    "full_text": "agent_result is not a dict: %r"
                                 % type(agent_result).__name__,
                    "paths": [], "original": agent_result}

        success = bool(agent_result.get("success"))
        paths = []
        arts = agent_result.get("artifacts")
        if isinstance(arts, (list, tuple)):
            for a in arts:
                if isinstance(a, str):
                    paths.append(a)
                elif isinstance(a, dict) and isinstance(a.get("path"), str):
                    paths.append(a["path"])

        error = agent_result.get("error")
        final_answer = agent_result.get("final_answer")
        if isinstance(final_answer, str) and final_answer.strip():
            answer_text = final_answer.strip()
        else:
            answer_text = ""

        # ---- locate quality info honestly (Phase 4 trace carries steps)
        quality = None
        steps = agent_result.get("steps")
        if isinstance(steps, list):
            for step in steps:
                if not isinstance(step, dict):
                    continue
                action = step.get("action") or {}
                if action.get("tool") == "evaluate_stitch":
                    obs = step.get("observation") or {}
                    res = obs.get("result") or {}
                    if isinstance(res, dict) and "quality_pass" in res:
                        quality = bool(res.get("quality_pass"))

        # ---- speech text (only claims backed by real fields)
        if success:
            parts = ["影像處理任務已完成。"]
            if quality is True:
                parts.append("品質檢查通過。")
            elif quality is False:
                parts.append("不過品質檢查未通過，請查看文字報告。")
            if paths:
                parts.append("產物已儲存。")
            speech = "".join(parts)
            if answer_text:
                # the agent's own final answer is user-facing text; keep it
                # verbatim (it is the model's answer, not our invention)
                speech = answer_text + " " + speech
        else:
            reason = _clean_error(error) if error else \
                "任務未完成。"
            if not error and not answer_text:
                reason = "任務未完成，請查看文字報告。"
            speech = "任務執行失敗：" + reason

        # ---- full text (paths verbatim, everything intact)
        full_lines = []
        if answer_text:
            full_lines.append(answer_text)
        full_lines.append("任務狀態：" + ("成功" if success else "失敗"))
        if error:
            # full text keeps the RAW error (for humans reading text);
            # only the speech version is cleaned of tracebacks
            full_lines.append("錯誤：%s" % str(error))
        if quality is not None:
            full_lines.append("品質檢查：" + ("通過" if quality else "未通過"))
        for p in paths:
            full_lines.append("產物：%s" % p)
        full_text = "\n".join(full_lines)

        return {"success": success, "speech_text": speech.strip(),
                "full_text": full_text, "paths": paths,
                "original": agent_result}
