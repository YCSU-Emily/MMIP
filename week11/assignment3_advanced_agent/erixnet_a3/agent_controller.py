"""Minimal Agent Controller — P1-B Agent Skill Testing loop.

Pipeline (P1-B spec):
    User Task
      -> Load Skills (real SkillRegistry content)
      -> Build Skill Descriptions (from full SKILL.md content)
      -> LLM Decision (strict JSON; message.content ONLY)
      -> Validate Skill Selection (schema + registry + params)
      -> Registry Lookup
      -> Skill Execution (subprocess on registry entrypoint, REAL)
      -> Observe Result
      -> LLM Final Response (grounded in the real execution result)

Hard rules implemented here:
* Local OpenAI-compatible API only (default http://127.0.0.1:33549).
  No external APIs. No API keys anywhere in code, prompts or traces.
* Decision must be strict JSON:
      {"selected_skill": str, "reason": str, "task_parameters": {}}
  validated against the REAL SkillRegistry. The model cannot invent
  skills: unknown names are rejected and NEVER executed. Invalid or
  incomplete output is never executed; limited format-repair retries
  are allowed and every retry is logged.
* ``reasoning_content`` is recorded for traceability only. It is never
  used as an instruction source — only ``message.content`` feeds the
  agent decision.
* ``finish_reason == "length"`` with incomplete JSON => that decision
  attempt fails. No guess-completion.
* Skills execute ONLY through their registry entrypoint (subprocess).
  Execution results are the real subprocess JSON — never fabricated,
  never asserted by the LLM.
* The final response is LLM-generated strictly from the real execution
  result. Execution failures must be reported as failures.

TEST DOUBLE NOTE: ``ScriptedLLMClient`` is a scripted stand-in used by
unit tests and by the Test C/D simulations of the P1-B evidence driver.
Runs using it are NOT real LLM evidence and must be labeled as such.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from erixnet_a3 import a2_compat
from erixnet_a3.skill_registry import SkillRegistry

A3_ROOT = a2_compat.A3_ROOT

DEFAULT_API_BASE = "http://127.0.0.1:33549"
DEFAULT_MODEL_ID = "Qwen3.8-27B-UD-Q4_K_M"
DEFAULT_MAX_TOKENS = 1024
DEFAULT_TEMPERATURE = 0.0
DEFAULT_LLM_TIMEOUT_S = 300
SKILL_TIMEOUT_S = 300

DECISION_SCHEMA_FIELDS = ("selected_skill", "reason", "task_parameters")


# --------------------------------------------------------------------- LLM layer
class LLMError(RuntimeError):
    """Local LLM request/parse failure (structured, never swallowed)."""


class LocalLLMClient:
    """OpenAI-compatible chat client for the LOCAL llama-server only."""

    def __init__(self, base_url: str = DEFAULT_API_BASE,
                 model_id: str = DEFAULT_MODEL_ID,
                 max_tokens: int = DEFAULT_MAX_TOKENS,
                 temperature: float = DEFAULT_TEMPERATURE,
                 timeout: int = DEFAULT_LLM_TIMEOUT_S):
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.timeout = timeout

    def chat(self, messages: List[Dict[str, str]]) -> Dict[str, Any]:
        """One chat completion. Returns a structured record (ok or error).

        Keys on ok:  ok, http_status, model_id, content,
                     reasoning_content, finish_reason, usage,
                     response_time_s
        Keys on err: ok=False, error, http_status, response_time_s,
                     model_id
        """
        payload = json.dumps({
            "model": self.model_id,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": False,
        }).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + "/v1/chat/completions", data=payload,
            headers={"Content-Type": "application/json"}, method="POST")
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body = r.read().decode("utf-8")
                status = r.status
        except Exception as e:  # noqa: BLE001 - structured failure record
            return {"ok": False,
                    "error": "%s: %s" % (type(e).__name__, e),
                    "http_status": None,
                    "response_time_s": round(time.time() - t0, 3),
                    "model_id": self.model_id}
        dt = round(time.time() - t0, 3)
        try:
            data = json.loads(body)
            choice = data["choices"][0]
            msg = choice["message"]
            usage = data.get("usage") or {}
            return {
                "ok": True,
                "http_status": status,
                "model_id": self.model_id,
                "content": msg.get("content") or "",
                "reasoning_content": msg.get("reasoning_content"),
                "finish_reason": choice.get("finish_reason"),
                "usage": {
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                    "total_tokens": usage.get("total_tokens"),
                },
                "response_time_s": dt,
            }
        except Exception as e:  # noqa: BLE001
            return {"ok": False,
                    "error": "bad response shape: %s" % e,
                    "http_status": status,
                    "response_time_s": dt,
                    "model_id": self.model_id}

    def health(self, timeout: int = 3) -> bool:
        try:
            with urllib.request.urlopen(self.base_url + "/health",
                                        timeout=timeout) as r:
                return r.status == 200
        except Exception:  # noqa: BLE001
            return False


class ScriptedLLMClient:
    """TEST DOUBLE (NOT real LLM evidence).

    Replays a scripted list of decision/final responses, each either a
    raw ``content`` string or a full chat-record dict. Used by unit
    tests and by the Test C/D simulations in the P1-B driver, which are
    explicitly labeled as simulations.
    """

    def __init__(self, responses: List[Any],
                 model_id: str = "SCRIPTED-DOUBLE (not a real LLM)"):
        self.responses = list(responses)
        self.model_id = model_id
        self.max_tokens = DEFAULT_MAX_TOKENS
        self.temperature = DEFAULT_TEMPERATURE
        self.call_count = 0

    def chat(self, messages: List[Dict[str, str]]) -> Dict[str, Any]:
        self.call_count += 1
        if not self.responses:
            return {"ok": False, "error": "scripted responses exhausted",
                    "http_status": None, "response_time_s": 0.0,
                    "model_id": self.model_id}
        r = self.responses.pop(0)
        if isinstance(r, dict):
            rec = dict(r)
            rec.setdefault("ok", True)
            rec.setdefault("content", "")
            rec.setdefault("model_id", self.model_id)
            rec.setdefault("finish_reason", "stop")
            rec.setdefault("usage", {"prompt_tokens": 0, "completion_tokens": 0,
                                     "total_tokens": 0})
            rec.setdefault("response_time_s", 0.0)
            rec.setdefault("http_status", 200 if rec["ok"] else None)
            rec.setdefault("reasoning_content", None)
            return rec
        return {"ok": True, "http_status": 200, "model_id": self.model_id,
                "content": r, "reasoning_content": None,
                "finish_reason": "stop",
                "usage": {"prompt_tokens": 0, "completion_tokens": 0,
                          "total_tokens": 0},
                "response_time_s": 0.0}

    def health(self, timeout: int = 3) -> bool:
        return True


# ------------------------------------------------------------ skill execution layer
# Per-skill CLI flag mapping, taken from the ACTUAL SKILL.md interfaces
# (never guessed). A skill absent here has no execution interface and
# the controller refuses to run it.
_SKILL_CLI_FLAGS: Dict[str, Dict[str, str]] = {
    "image_quality_analysis": {
        "image": "--input",
        "output_json": "--output-json",
    },
    "image_geometry_transform": {
        "image": "--input",
        "op": "--op",
        "output": "--output",
        "width": "--width",
        "height": "--height",
        "box": "--box",
        "angle": "--angle",
        "matrix": "--matrix",
        "ref": "--ref",
    },
}

# parameters whose values are file paths that must stay inside workdir
_OUTPUT_PARAM_KEYS = ("output", "output_json")


class SkillExecutor:
    """Executes skills ONLY via their registry entrypoint (subprocess)."""

    def __init__(self, registry: SkillRegistry,
                 timeout: int = SKILL_TIMEOUT_S):
        self.registry = registry
        self.timeout = timeout
        self.executed: List[Dict[str, Any]] = []  # audit of every run

    def execute(self, skill_name: str,
                params: Dict[str, Any]) -> Dict[str, Any]:
        rec: Dict[str, Any] = {"skill": skill_name,
                               "params": dict(params)}
        # 1) registry lookup (unknown skills raise KeyError upstream;
        #    re-assert here so the executor is safe standalone)
        try:
            meta = self.registry.metadata(skill_name)
        except KeyError as e:
            rec.update(status="harness_error",
                       error="unknown skill (registry rejected): %s" % e)
            self.executed.append(rec)
            return rec
        rec["entrypoint"] = str(self.registry.entrypoint(skill_name))
        # 2) execution interface must be known
        flags = _SKILL_CLI_FLAGS.get(skill_name)
        if flags is None:
            rec.update(status="harness_error",
                       error="no execution interface registered for %r "
                             "(refusing to guess CLI arguments)" % skill_name)
            self.executed.append(rec)
            return rec
        # 3) build argv (only keys the interface knows; all validated
        #    already by the controller, re-guarded here)
        argv: List[str] = []
        for key, value in params.items():
            flag = flags.get(key)
            if flag is None:
                rec.update(status="harness_error",
                           error="parameter %r has no CLI mapping for %r"
                                 % (key, skill_name))
                self.executed.append(rec)
                return rec
            argv.extend([flag, self._fmt(value)])
        rec["argv"] = argv
        # 4) REAL subprocess execution
        t0 = time.time()
        try:
            p = subprocess.run(
                [sys.executable, rec["entrypoint"], *argv],
                capture_output=True, text=True, timeout=self.timeout,
                cwd=str(A3_ROOT))
        except subprocess.TimeoutExpired:
            rec.update(status="harness_error",
                       error="skill subprocess timed out after %ss"
                             % self.timeout,
                       duration_s=round(time.time() - t0, 3))
            self.executed.append(rec)
            return rec
        dt = round(time.time() - t0, 3)
        rec.update(exit_code=p.returncode, stdout=p.stdout,
                   stderr=p.stderr, duration_s=dt)
        # 5) parse the skill's JSON (skills print exactly one JSON object)
        parsed: Optional[Any] = None
        parse_err = None
        try:
            parsed = json.loads(p.stdout)
        except (json.JSONDecodeError, ValueError) as e:
            parse_err = "stdout is not valid JSON: %s" % e
        rec["result"] = parsed
        skill_status = parsed.get("status") if isinstance(parsed, dict) else None
        if p.returncode == 0 and parsed is not None:
            rec["status"] = "ok"
        elif skill_status == "error":
            rec["status"] = "skill_error"  # structured skill failure
        elif parse_err:
            rec["status"] = "harness_error"
            rec["error"] = parse_err
        else:
            rec["status"] = "skill_error"
        rec["skill_status"] = skill_status
        self.executed.append(rec)
        return rec

    @staticmethod
    def _fmt(value: Any) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)


# ------------------------------------------------------------------ validation
def _extract_json_object(text: str) -> Tuple[Optional[Any], Optional[str]]:
    """Parse the decision JSON from LLM content (strict, minimal help:
    strip a single ```json fence if the model added one)."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
        s = s.strip()
    try:
        return json.loads(s), None
    except (json.JSONDecodeError, ValueError) as e:
        # last-ditch: first { ... last } span
        i, j = s.find("{"), s.rfind("}")
        if 0 <= i < j:
            try:
                return json.loads(s[i:j + 1]), None
            except (json.JSONDecodeError, ValueError):
                pass
        return None, "not valid JSON: %s" % e


def validate_decision(obj: Any, registry: SkillRegistry,
                      workdir: Optional[Path] = None) -> Tuple[Optional[Dict], List[str]]:
    """Validate a parsed decision object. Returns (params, errors).

    params = the validated task_parameters dict (ready to execute).
    errors = every concrete problem (empty when valid).
    """
    errors: List[str] = []
    if not isinstance(obj, dict):
        return None, ["decision must be a JSON object, got %s"
                      % type(obj).__name__]
    for f in DECISION_SCHEMA_FIELDS:
        if f not in obj:
            errors.append("missing field %r" % f)
    if errors:
        return None, errors
    sel = obj["selected_skill"]
    if not isinstance(sel, str) or not sel.strip():
        return None, ["selected_skill must be a non-empty string"]
    reason = obj["reason"]
    if not isinstance(reason, str) or not reason.strip():
        errors.append("reason must be a non-empty string")
    params_in = obj["task_parameters"]
    if not isinstance(params_in, dict):
        return None, errors + ["task_parameters must be an object"]
    if sel == "none":
        if params_in:
            errors.append("task_parameters must be {} when "
                          "selected_skill is 'none'")
        if errors:
            return None, errors
        return {}, errors
    # registry check: no invented skills
    try:
        meta = registry.metadata(sel)
    except KeyError:
        return None, ["selected_skill %r does not exist in the registry "
                      "(discovered: %s)" % (sel, ", ".join(registry.names()))]
    spec = meta.get("inputs", {})
    unknown = [k for k in params_in if k not in spec]
    if unknown:
        errors.append("unknown parameter(s) %s for %r (allowed: %s)"
                      % (unknown, sel, sorted(spec)))
    for k, v in spec.items():
        if v.get("required") and k not in params_in:
            errors.append("missing required parameter %r for %r" % (k, sel))
    for k, v in params_in.items():
        if k not in spec:
            continue
        t = spec[k].get("type")
        if t == "int":
            if not isinstance(v, int) or isinstance(v, bool):
                errors.append("parameter %r must be int" % k)
        elif t == "float":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                errors.append("parameter %r must be float" % k)
        elif t == "str" or t == "string":
            if not isinstance(v, str):
                errors.append("parameter %r must be string" % k)
        elif t == "image_path" or t == "path":
            if not isinstance(v, str):
                errors.append("parameter %r must be a path string" % k)
            elif workdir is not None and k in _OUTPUT_PARAM_KEYS:
                p = Path(v).expanduser()
                if not p.is_absolute():
                    p = (A3_ROOT / p).resolve()
                else:
                    p = p.resolve()
                wd = Path(workdir).resolve()
                if wd not in p.parents and p != wd:
                    errors.append("parameter %r must be inside workdir %s"
                                  % (k, wd))
        elif t == "enum":
            if not isinstance(v, str) or v not in spec[k].get("values", []):
                errors.append("parameter %r must be one of %s"
                              % (k, spec[k].get("values")))
        # unknown types are passed through (registry already validated)
    if errors:
        return None, errors
    return params_in, errors


# ------------------------------------------------------------- prompt building
def _skill_prompt_block(registry: SkillRegistry) -> str:
    blocks = []
    for name in registry.names():
        fc = registry.full_content(name)
        meta = fc["metadata"]
        spec_in = json.dumps(meta.get("inputs", {}), ensure_ascii=False)
        spec_out = json.dumps(meta.get("outputs", {}), ensure_ascii=False)
        blocks.append(
            "### Skill: %s (v%s)\n"
            "用途: %s\n"
            "輸入規格 (inputs): %s\n"
            "輸出規格 (outputs): %s\n\n"
            "%s\n" % (name, meta.get("version"), meta.get("description"),
                      spec_in, spec_out, fc["body"].strip()))
    return "\n\n".join(blocks)


_DECISION_SYSTEM = (
    "你是 EriXNet 影像 Agent 的決策模組。使用者會給你一个影像任務。\n"
    "下方列出你目前可使用的所有 Agent Skills（含完整說明與輸入規格）。\n"
    "你必須選擇「最多一個」最合適的 Skill，並給出它的執行參數。\n\n"
    "【回覆格式（硬性）】只回覆一個 JSON 物件，不得有任何其他文字、"
    "不得用 Markdown 代碼欄位包起來：\n"
    "{{\"selected_skill\": \"<skill 名稱>\", "
    "\"reason\": \"<選擇理由>\", \"task_parameters\": {{}}}}\n\n"
    "【規則】\n"
    "1. selected_skill 必須是上面列出的 skill 名稱之一；"
    "沒有合適 skill 時填 \"none\"。不得發明不存在的 skill。\n"
    "2. task_parameters 的 key 只能是該 skill 輸入規格中定義的 key；"
    "必填 key 必須給出；不得多餘或發明明。\n"
    "3. 所有輸出檔路徑（output / output_json）必須位於工作目錄之下"
    "（工作目錄會在任務中給出）。\n"
    "4. 參數值必須與規格型別一致（例如 angle 是數字、box 是 \"x,y,w,h\" 字串）。\n")


_DECISION_USER = (
    "工作目錄：{workdir}\n\n"
    "使用者任務：\n{task}\n\n"
    "可用 Skills：\n\n{skills}\n\n"
    "現在請只回覆符合格式的決策 JSON 物件。")

_REPAIR_USER = (
    "你上一次的回覆不是有效的決策 JSON。錯誤：{errors}\n"
    "請重新回覆，只給出符合格式的單一 JSON 物件：\n"
    "{{\"selected_skill\": ..., \"reason\": ..., \"task_parameters\": {{}}}}")

_FINAL_SYSTEM = (
    "你是 EriXNet 影像 Agent。下面會給你一次 skill 執行的真實結果"
    "（subprocess 實際回傳，可能成功或失敗）。\n"
    "請僅依據該實際結果，用繁體中文簡短回答使用者的任務。\n"
    "如果執行結果 status 是 \"error\"、或本次沒有執行任何 skill，"
    "必須如實說明失敗與原因，絕對不得宣稱成功或捏造結果。")

_FINAL_USER = ("使用者任務：\n{task}\n\n"
               "Selected skill：{skill}\n\n"
               "執行結果（真實）：\n{result_json}\n\n"
               "請現在回答使用者。")


# ------------------------------------------------------------------- controller
class AgentController:
    """Minimal P1-B agent: decide (LLM) -> validate -> execute (real)
    -> respond (LLM, grounded in the real result)."""

    def __init__(self, llm: Optional[Any] = None,
                 registry: Optional[SkillRegistry] = None,
                 executor: Optional[SkillExecutor] = None,
                 workdir: Optional[Path] = None,
                 max_decision_retries: int = 3):
        self.llm = llm if llm is not None else LocalLLMClient()
        self.registry = registry if registry is not None else SkillRegistry()
        self.executor = (executor if executor is not None
                         else SkillExecutor(self.registry))
        self.workdir = Path(workdir) if workdir else None
        self.max_decision_retries = max_decision_retries
        self.llm_calls: List[Dict[str, Any]] = []
        self.llm_time_s = 0.0
        self.llm_usage = {"prompt_tokens": 0, "completion_tokens": 0,
                          "total_tokens": 0}

    # ------------------------------------------------------------- internals
    def _chat(self, messages: List[Dict[str, str]],
              kind: str) -> Dict[str, Any]:
        rec = self.llm.chat(messages)
        rec2 = dict(rec)
        rec2["kind"] = kind
        self.llm_calls.append(rec2)
        if rec.get("ok"):
            self.llm_time_s = round(self.llm_time_s + rec["response_time_s"], 3)
            u = rec.get("usage") or {}
            for k in self.llm_usage:
                self.llm_usage[k] = (self.llm_usage.get(k) or 0) + \
                    (u.get(k) or 0)
        return rec2

    def _decide(self, task: str) -> Tuple[Optional[Dict], List[Dict[str, Any]],
                                          str]:
        """LLM decision with validation + limited format repair.

        Returns (decision_or_none, attempts, outcome) where outcome in
        {"ok", "none", "invalid_after_retries", "llm_error"}.
        """
        attempts: List[Dict[str, Any]] = []
        system = _DECISION_SYSTEM
        user = _DECISION_USER.format(workdir=str(self.workdir)
                                     if self.workdir else "<未指定>",
                                     task=task,
                                     skills=_skill_prompt_block(self.registry))
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        last_errors: List[str] = []
        for attempt in range(1, self.max_decision_retries + 1):
            rec = self._chat(messages, "decision")
            attempt_rec: Dict[str, Any] = {
                "attempt": attempt,
                "ok": rec.get("ok"),
                "http_status": rec.get("http_status"),
                "finish_reason": rec.get("finish_reason"),
                "usage": rec.get("usage"),
                "reasoning_len": len(rec.get("reasoning_content") or "")
                if rec.get("ok") else None,
                "content_len": len(rec.get("content") or "")
                if rec.get("ok") else None,
                "response_time_s": rec.get("response_time_s"),
                "error": rec.get("error"),
            }
            if not rec.get("ok"):
                attempt_rec.update(valid=False, errors=[rec.get("error")])
                attempts.append(attempt_rec)
                last_errors = [rec.get("error") or "llm request failed"]
                messages = [{"role": "system", "content": system},
                            {"role": "user",
                             "content": _REPAIR_USER.format(
                                 errors="; ".join(last_errors))}]
                continue
            content = rec["content"]
            # truncated output can never be a complete decision
            if rec.get("finish_reason") == "length":
                attempt_rec.update(valid=False,
                                   errors=["finish_reason=length: output "
                                           "truncated; decision considered "
                                           "failed (no guess-completion)"],
                                   raw_content=content[:500])
                attempts.append(attempt_rec)
                last_errors = attempt_rec["errors"]
                messages = [{"role": "system", "content": system},
                            {"role": "user",
                             "content": _REPAIR_USER.format(
                                 errors="; ".join(last_errors))}]
                continue
            obj, jerr = _extract_json_object(content)
            if jerr or obj is None:
                attempt_rec.update(valid=False,
                                   errors=[jerr or "parsed object is null"],
                                   raw_content=content[:500])
                attempts.append(attempt_rec)
                last_errors = [jerr or "parsed object is null"]
                messages = [{"role": "system", "content": system},
                            {"role": "user",
                             "content": _REPAIR_USER.format(
                                 errors="; ".join(last_errors))}]
                continue
            params, verr = validate_decision(obj, self.registry,
                                             self.workdir)
            if verr:
                attempt_rec.update(valid=False, errors=verr,
                                   parsed=obj, raw_content=content[:500])
                attempts.append(attempt_rec)
                last_errors = verr
                messages = [{"role": "system", "content": system},
                            {"role": "user",
                             "content": _REPAIR_USER.format(
                                 errors="; ".join(verr))}]
                continue
            decision = {"selected_skill": obj["selected_skill"],
                        "reason": obj["reason"],
                        "task_parameters": params}
            attempt_rec.update(valid=True, parsed=obj,
                               raw_content=content[:500])
            attempts.append(attempt_rec)
            if decision["selected_skill"] == "none":
                return decision, attempts, "none"
            return decision, attempts, "ok"
        return None, attempts, "invalid_after_retries"

    # ----------------------------------------------------------------- public
    def run_task(self, task: str) -> Dict[str, Any]:
        """Run the full P1-B loop for one user task; return the trace."""
        trace: Dict[str, Any] = {
            "task": task,
            "api_base": getattr(self.llm, "base_url", None),
            "model_id": getattr(self.llm, "model_id", None),
            "llm_is_real": not isinstance(self.llm, ScriptedLLMClient),
            "skills_loaded": self.registry.names(),
            "skills_loaded_full": {
                n: {"description": self.registry.metadata(n).get("description"),
                    "entrypoint": str(self.registry.entrypoint(n))}
                for n in self.registry.names()},
        }
        decision, attempts, outcome = self._decide(task)
        trace["decision_attempts"] = attempts
        trace["decision"] = decision
        trace["decision_outcome"] = outcome
        trace["decision_retries_used"] = max(0, len(attempts) - 1) \
            if attempts else 0

        execution: Optional[Dict[str, Any]] = None
        registry_lookup: Optional[Dict[str, Any]] = None
        if decision is not None and decision["selected_skill"] != "none":
            name = decision["selected_skill"]
            try:
                meta = self.registry.metadata(name)
                registry_lookup = {"skill": name, "found": True,
                                   "entrypoint": str(
                                       self.registry.entrypoint(name)),
                                   "version": meta.get("version")}
            except KeyError as e:  # defensive; validation already blocks
                registry_lookup = {"skill": name, "found": False,
                                   "error": str(e)}
            trace["registry_lookup"] = registry_lookup
            if registry_lookup.get("found"):
                execution = self.executor.execute(name,
                                                  decision["task_parameters"])
            else:
                execution = {"status": "harness_error",
                             "error": "registry lookup failed; not executed",
                             "skill": name}
        elif decision is not None:
            trace["registry_lookup"] = {
                "skill": "none", "found": True,
                "note": "LLM selected no skill; nothing to execute"}
        trace["execution"] = execution

        # final response, grounded in the REAL execution result
        if execution is not None:
            result_for_llm = {
                "executed": True,
                "skill": execution.get("skill"),
                "exit_code": execution.get("exit_code"),
                "skill_status": execution.get("skill_status"),
                "result": execution.get("result"),
                "duration_s": execution.get("duration_s"),
                "error": execution.get("error"),
            }
        else:
            result_for_llm = {
                "executed": False,
                "reason": ("no skill selected"
                           if decision is not None
                           else "decision failed after %d attempts"
                           % len(attempts)),
            }
        final_user = _FINAL_USER.format(
            task=task,
            skill=decision["selected_skill"] if decision else "<none>",
            result_json=json.dumps(result_for_llm, ensure_ascii=False,
                                   indent=2)[:6000])
        frec = self._chat([{"role": "system", "content": _FINAL_SYSTEM},
                           {"role": "user", "content": final_user}],
                          "final_response")
        trace["final_response"] = {
            "text": frec.get("content", "") if frec.get("ok") else "",
            "ok": frec.get("ok"),
            "error": frec.get("error"),
            "finish_reason": frec.get("finish_reason"),
            "usage": frec.get("usage"),
            "response_time_s": frec.get("response_time_s"),
            "grounded_in_real_execution": execution is not None,
        }
        trace["totals"] = {
            "llm_calls": len(self.llm_calls),
            "llm_time_s": self.llm_time_s,
            "llm_tokens": dict(self.llm_usage),
            "skill_executions": len(self.executor.executed),
            "skill_execution_time_s": round(
                sum(e.get("duration_s") or 0 for e in self.executor.executed),
                3),
        }
        return trace
