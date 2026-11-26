"""EriXNet Phase 6 — Voice Request Adapter.

Pipeline stage: STT result -> agent-ready task text.

Hard rules (spec §七):
* Only a success=True STT result can produce a task.
* Empty recognized text never reaches the Agent.
* The recognized text is NEVER rewritten, expanded, or "helpfully"
  completed: no invented image paths, no rewording of the user's command.
  ``task_text`` is ALWAYS a verbatim copy of ``recognized_text``.
* The original recognized text is always preserved in the result.

Phase 6 only: this adapter does NOT call ReActAgent (that is Phase 7).
"""

import unicodedata


def _is_blank(text):
    """Whitespace-only check that also treats CJK ideographic space /
    zero-width chars as blank (unicodedata-based, no hard-coded chars)."""
    if not isinstance(text, str):
        return True
    return not any(not unicodedata.category(c).startswith("C")
                   and c not in " \t\r\n\u3000" for c in text)


class VoiceRequestAdapter:
    """Turns an STT result dict into an agent-ready task dict."""

    def build_task(self, stt_result):
        out = {"success": False, "recognized_text": None, "task_text": None,
               "language": None, "error": None}
        if not isinstance(stt_result, dict):
            out["error"] = ("stt_result must be a dict, got %r"
                            % type(stt_result).__name__)
            return out
        if not stt_result.get("success"):
            out["error"] = ("STT did not succeed — no task is generated. "
                            "original error: %s"
                            % stt_result.get("error", "unknown"))
            return out
        text = stt_result.get("text")
        if not isinstance(text, str):
            out["error"] = "STT text field is not a string: %r" % type(text)
            return out
        out["recognized_text"] = text      # verbatim, always preserved
        out["language"] = stt_result.get("language")
        if _is_blank(text):
            out["error"] = "recognized text is empty — nothing to execute"
            return out
        out["task_text"] = text            # verbatim copy — no rewriting
        out["success"] = True
        return out
