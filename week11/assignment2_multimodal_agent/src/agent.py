"""ReAct agent (Phase 4, v1) over the eight pipeline tools.

Honesty note (do NOT describe this module as LLM-based reasoning):
v1 uses a RuleBasedPlanner. The next (thought, action) is derived from
explicit task state (task intent + observed tool results + known inputs),
and the rules BRANCH on intent and results — this is not a fixed F1->F8
script and no LLM is involved. The Planner interface is isolated so an
LLMPlanner can replace RuleBasedPlanner later:

    ReActAgent -> Planner -> { RuleBasedPlanner, (future) LLMPlanner }

Guarantees:
  - every tool call goes through the Tool Registry (execute_tool); the
    agent never imports or calls the raw functions;
  - unknown tools / invalid arguments are refused by the registry and
    recorded as structured error observations — never faked;
  - bounded: max_steps actions per run, max_retries per identical action,
    plus a loop guard (same action repeated without state change stops);
  - the execution trace is JSON-serializable: the registry already strips
    the dual-layer "_internal" ndarray channel from observations, and all
    arguments the planner builds are JSON-safe (paths as strings, lists);
  - no shell execution, no file access outside the paths the user task /
    known inputs explicitly name.
"""

import json
import os
import re
import tempfile
import uuid

from src.tool_registry import ToolRegistry


class Planner:
    """Interface: given task state, decide the next thought + action (or
    the final answer). An LLMPlanner can implement the same contract."""

    name = "planner"

    def plan(self, state, task):
        """Return {"thought": str, "rule": str,
                   "action": {"tool": str, "arguments": dict} | None,
                   "final": {"success": bool, "answer": str,
                             "artifacts": [str], "error": str|None} | None}.
        'action' and 'final' are mutually exclusive; 'final' wins if both
        are set."""
        raise NotImplementedError


STITCH, INSPECT, EVALUATE = "stitch", "inspect", "evaluate"
STITCH_WORDS = ("拼接", "全景", "stitch")
EVAL_WORDS = ("評估", "品質", "evaluate", "quality")
INSPECT_WORDS = ("檢查", "影像資訊", "尺寸", "解析度", "inspect")
SAVE_WORDS = ("儲存", "保存", "產物", "save", "artifact")

IMAGE_PATH_RE = re.compile(r"[\w./~\-]+\.(?:png|jpe?g|webp|bmp)",
                           re.IGNORECASE)


def classify_task(task):
    """Classify the task intent from its wording (bilingual keywords)."""
    t = task.lower()
    if any(w in t for w in STITCH_WORDS):
        return STITCH
    if any(w in t for w in EVAL_WORDS):
        return EVALUATE
    if any(w in t for w in INSPECT_WORDS):
        return INSPECT
    return None


def extract_paths(task):
    """Image file paths explicitly named in the task text."""
    return IMAGE_PATH_RE.findall(task)


def _action(tool, arguments, thought, rule):
    return {"thought": thought, "rule": rule,
            "action": {"tool": tool, "arguments": arguments}, "final": None}


def _final(success, answer, artifacts=None, error=None, thought=""):
    return {"thought": thought, "rule": "final", "action": None,
            "final": {"success": success, "answer": answer,
                      "artifacts": artifacts or [], "error": error}}


class RuleBasedPlanner(Planner):
    """Selects the next tool from task intent + observed state.

    State keys consumed: intent, paths, image1, image2, panorama, image,
    inspect1, inspect2, kp1, kp2, match, homo, stitch, eval, save,
    wants_eval, wants_save, work_dir."""

    name = "rule-based"

    def plan(self, state, task):
        intent = state.get("intent")
        if intent == STITCH:
            return self._plan_stitch(state)
        if intent == INSPECT:
            return self._plan_inspect(state)
        if intent == EVALUATE:
            return self._plan_evaluate(state)
        return _final(False,
                      "無法判斷任務類型（未找到拼接/檢查/評估相關指示）。",
                      error="unrecognized task intent",
                      thought="任務文字無法對應到任何已知任務類型。")

    # --- stitch -----------------------------------------------------------
    def _plan_stitch(self, s):
        if not (s.get("image1") and s.get("image2")):
            paths = s.get("paths") or []
            if len(paths) >= 2:
                return _action(
                    "acquire_photo_pair",
                    {"sources": paths[:2], "output_dir": s["work_dir"]},
                    "任務是拼接兩張照片。目前狀態中還沒有影像；任務中提供了 "
                    "兩張路徑 %s，先執行 acquire_photo_pair 取得並驗證"
                    "（解碼成功才算數）。" % paths[:2],
                    "stitch.need_images")
            return _final(False, "無法開始拼接：任務中沒有找到兩張照片路徑。",
                          error="task contains fewer than 2 image paths",
                          thought="需要兩張照片路徑才能開始拼接。")
        if s.get("inspect1") is None:
            return _action("inspect_image", {"image": s["image1"]},
                           "已取得 image1 (%s)。拼接前先檢查其解析度與"
                           "格式，確認解碼正常。" % s["image1"],
                           "stitch.inspect1")
        if s.get("inspect2") is None:
            return _action("inspect_image", {"image": s["image2"]},
                           "image1 已檢查。接著檢查 image2 (%s)。" % s["image2"],
                           "stitch.inspect2")
        if s.get("kp1") is None:
            return _action("detect_keypoints", {"image": s["image1"]},
                           "兩張影像資訊都已確認。尚未偵測特徵點，先對 "
                           "image1 執行 detect_keypoints。",
                           "stitch.detect1")
        if s.get("kp2") is None:
            return _action("detect_keypoints", {"image": s["image2"]},
                           "image1 的特徵點已偵測到 %s 個。接著對 image2 "
                           "偵測。" % (s["kp1"].get("keypoint_count", "?"),),
                           "stitch.detect2")
        if s.get("match") is None:
            kp1, kp2 = s["kp1"], s["kp2"]
            if not kp1.get("keypoint_count") or not kp2.get("keypoint_count"):
                which = "image1" if not kp1.get("keypoint_count") else "image2"
                return _final(
                    False, "拼接失敗：%s 偵測不到任何特徵點，無法比對。" % which,
                    error="no keypoints detected in %s" % which,
                    thought="特徵點為零，比對沒有意義，停止。")
            return _action(
                "match_features",
                {"descriptors1": kp1["descriptors"],
                 "descriptors2": kp2["descriptors"]},
                "image1 有 %s 個、image2 有 %s 個特徵點。執行 match_features "
                "做 Lowe's ratio 比對。"
                % (kp1["keypoint_count"], kp2["keypoint_count"]),
                "stitch.match")
        if s.get("homo") is None:
            m = s["match"]
            if m.get("good_match_count", 0) < 4:
                return _final(
                    False, "拼接失敗：只有 %s 組有效匹配（<4），無法估計"
                    "同構變換。" % m.get("good_match_count", 0),
                    error="insufficient good matches: %s"
                          % m.get("good_match_count", 0),
                    thought="RANSAC 至少需要 4 組非共線點對，目前不足，停止。")
            return _action(
                "estimate_homography",
                {"keypoints1": s["kp1"]["keypoints"],
                 "keypoints2": s["kp2"]["keypoints"],
                 "good_matches": m["good_matches"]},
                "比對得到 %s 組有效匹配。用 RANSAC 估計 image2→image1 的"
                "同構變換。" % m["good_match_count"],
                "stitch.homography")
        if s.get("stitch") is None:
            return _action(
                "stitch_images",
                {"image1": s["image1"], "image2": s["image2"],
                 "homography": s["homo"]["homography_matrix"],
                 "save_path": os.path.join(s["work_dir"],
                                           "agent_panorama_%s.png"
                                           % s["run_id"])},
                "同構變換已估計（inliers: %s）。執行 stitch_images 做透視"
                "變形 + 重疊混合，並把 panorama 存到工作目錄。"
                % s["homo"].get("inlier_count", "?"),
                "stitch.stitch")
        if s.get("wants_eval") and s.get("eval") is None:
            return _action(
                "evaluate_stitch",
                {"stitch_result": s["stitch"],
                 "homography_result": s["homo"],
                 "matching_result": s["match"]},
                "Panorama 已產生（%s）。任務要求評估結果，執行 "
                "evaluate_stitch。"
                % (s["stitch"].get("panorama_path") or "<ndarray>"),
                "stitch.evaluate")
        if s.get("wants_save") and s.get("save") is None:
            args = {"panorama": s["stitch"].get("panorama_path"),
                    "image1": s["image1"], "image2": s["image2"],
                    "keypoints1": s["kp1"]["keypoints"],
                    "keypoints2": s["kp2"]["keypoints"],
                    "good_matches": s["match"]["good_matches"],
                    "output_dir": s["work_dir"], "prefix": "agent"}
            if s.get("eval") is not None:
                args["evaluation_result"] = s["eval"]
            return _action("save_artifacts", args,
                           "Panorama 已產生。任務要求儲存所有產物，執行 "
                           "save_artifacts（不覆寫既有檔案）。",
                           "stitch.save")
        pano = s["stitch"]
        extra = ""
        if s.get("eval") is not None:
            extra = " 品質評估 quality_pass=%s。" % s["eval"].get("quality_pass")
        artifacts = (s.get("save") or {}).get("saved_files") or (
            [pano["panorama_path"]] if pano.get("panorama_path") else [])
        return _final(
            True,
            "拼接完成：panorama %sx%s，輸出 %s%s"
            % (pano.get("panorama_width", "?"),
               pano.get("panorama_height", "?"),
               pano.get("panorama_path") or "<未儲存>", extra),
            artifacts,
            thought="拼接任務的所有必要步驟已完成，任務結束。")

    # --- inspect ----------------------------------------------------------
    def _plan_inspect(self, s):
        img = s.get("image")
        if not img:
            return _final(False, "無法檢查：任務中沒有圖片路徑。",
                          error="no image path found in task",
                          thought="inspect_image 需要一個圖片路徑。")
        if s.get("inspect_done"):
            r = s["inspect_result"] or {}
            summ = r.get("summary") or {}
            return _final(
                True,
                "影像檢查完成：%s（%sx%s, %s 通道, dtype=%s, 平均亮度 %s）。"
                % (img, summ.get("width", "?"), summ.get("height", "?"),
                   summ.get("channels", "?"), summ.get("dtype", "?"),
                   round(summ.get("mean_brightness", float("nan")), 2)),
                thought="inspect_image 已執行完畢，任務只要求檢查影像資訊，結束。")
        return _action("inspect_image", {"image": img},
                       "任務只要求檢查影像資訊（尺寸/通道/亮度等）。尚未執行 "
                       "inspect_image，現在對 %s 執行。" % img,
                       "inspect.run")

    # --- evaluate ---------------------------------------------------------
    def _plan_evaluate(self, s):
        pano = s.get("panorama")
        if not pano:
            return _final(False, "無法評估：任務中沒有 Panorama 路徑。",
                          error="no panorama path found in task",
                          thought="evaluate_stitch 需要一個 panorama 路徑。")
        if s.get("eval") is None:
            return _action("evaluate_stitch", {"stitch_result": pano},
                           "任務只要求評估既有 panorama（%s）。尚未執行 "
                           "evaluate_stitch，現在執行。" % pano,
                           "evaluate.run")
        if s.get("wants_save") and s.get("save") is None:
            return _action(
                "save_artifacts",
                {"panorama": pano, "evaluation_result": s["eval"],
                 "output_dir": s["work_dir"], "prefix": "agent_eval"},
                "評估已完成。任務要求儲存，執行 save_artifacts。",
                "evaluate.save")
        e = s["eval"]
        artifacts = (s.get("save") or {}).get("saved_files") or [pano]
        return _final(
            True,
            "評估完成：quality_pass=%s；%s"
            % (e.get("quality_pass", "?"), e.get("summary", "")),
            artifacts,
            thought="評估已完成且無其他要求，任務結束。")


class ReActAgent:
    """ReAct loop: plan -> execute via registry -> observe -> repeat.

    run() returns the JSON-serializable execution trace:
      {task, planner, intent, success, max_steps,
       steps: [{step, thought, rule, action, observation}],
       final_answer, artifacts, error}
    """

    def __init__(self, registry=None, planner=None, max_steps=15,
                 max_retries=1, work_dir=None):
        self.registry = registry if registry is not None else ToolRegistry()
        self.planner = planner if planner is not None else RuleBasedPlanner()
        if not isinstance(max_steps, int) or max_steps < 1:
            raise ValueError("max_steps must be a positive int")
        if not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError("max_retries must be a non-negative int")
        self.max_steps = max_steps
        self.max_retries = max_retries
        self.work_dir = work_dir or tempfile.mkdtemp(prefix="erixnet_agent_")
        self.trace = None

    # -- state management ---------------------------------------------------
    def _init_state(self, task, known_inputs):
        state = {
            "task": task,
            "intent": classify_task(task),
            "paths": extract_paths(task),
            "wants_eval": any(w in task.lower() for w in EVAL_WORDS),
            "wants_save": any(w in task.lower() for w in SAVE_WORDS),
            "work_dir": self.work_dir,
            "run_id": uuid.uuid4().hex[:8],
            "image": None, "image1": None, "image2": None, "panorama": None,
            "inspect1": None, "inspect2": None, "inspect_done": False,
            "inspect_result": None,
            "kp1": None, "kp2": None, "match": None, "homo": None,
            "stitch": None, "eval": None, "save": None,
        }
        if known_inputs:
            for key in ("image", "image1", "image2", "panorama"):
                if key in known_inputs and known_inputs[key]:
                    state[key] = known_inputs[key]
        if not state["image"] and state["paths"]:
            state["image"] = state["paths"][0]
        if state["intent"] == EVALUATE and not state["panorama"] \
                and state["paths"]:
            state["panorama"] = state["paths"][0]
        return state

    def _update_state(self, state, tool, args, obs):
        """Fold an observation into the state (JSON-safe data only)."""
        res = obs.get("result") if isinstance(obs.get("result"), dict) else None
        if tool == "acquire_photo_pair" and res:
            imgs = res.get("images") or []
            if len(imgs) >= 1:
                state["image1"] = imgs[0].get("file_path")
            if len(imgs) >= 2:
                state["image2"] = imgs[1].get("file_path")
        elif tool == "inspect_image" and res:
            if state.get("intent") == INSPECT:
                state["inspect_done"] = True
                state["inspect_result"] = res
            elif args.get("image") == state.get("image1"):
                state["inspect1"] = res
            else:
                state["inspect2"] = res
        elif tool == "detect_keypoints" and res:
            if args.get("image") == state.get("image1"):
                state["kp1"] = res
            else:
                state["kp2"] = res
        elif tool == "match_features" and res:
            state["match"] = res
        elif tool == "estimate_homography" and res:
            state["homo"] = res
        elif tool == "stitch_images" and res:
            state["stitch"] = res
        elif tool == "evaluate_stitch" and res:
            state["eval"] = res
        elif tool == "save_artifacts" and res:
            state["save"] = res

    # -- main loop ----------------------------------------------------------
    def run(self, user_task, known_inputs=None):
        state = self._init_state(user_task, known_inputs)
        steps, retries, final = [], {}, None
        prev_sig = None
        for i in range(1, self.max_steps + 1):
            plan = self.planner.plan(state, user_task)
            if plan.get("final") is not None:
                final = plan["final"]
                break
            action = plan.get("action")
            if action is None:
                final = {"success": False,
                         "answer": "planner 未產生 action 或 final。",
                         "artifacts": [],
                         "error": "planner produced neither action nor final"}
                break
            args = action.get("arguments", {})
            sig = (action["tool"],
                   json.dumps(args, sort_keys=True, default=str,
                              ensure_ascii=False))
            # loop guard: identical action twice in a row without a retry
            # pending means the state is not advancing — stop, don't spin.
            if sig == prev_sig and sig not in retries:
                final = {"success": False,
                         "answer": "agent 停止：同一 action 重複且狀態未"
                                   "改變（無限循環保護）。",
                         "artifacts": [],
                         "error": "loop guard: repeated action %s"
                                  % action["tool"]}
                break
            obs = self.registry.execute_tool(action["tool"], args)
            steps.append({
                "step": i,
                "thought": plan.get("thought", ""),
                "rule": plan.get("rule", ""),
                "action": {"tool": action["tool"], "arguments": args},
                "observation": obs,
            })
            if not obs.get("success"):
                # envelope failure (unknown tool / validation / exception):
                # bounded retry, then stop.
                if retries.get(sig, 0) < self.max_retries:
                    retries[sig] = retries.get(sig, 0) + 1
                    prev_sig = None  # allow exactly one retry
                    continue
                final = {"success": False,
                         "answer": "工具執行失敗，停止任務：%s"
                         % obs.get("error"),
                         "artifacts": [], "error": obs.get("error")}
                break
            self._update_state(state, action["tool"], args, obs)
            res = obs.get("result")
            if isinstance(res, dict) and res.get("success") is False:
                # tool-level failure: deterministic for these inputs —
                # record it, stop; do NOT continue with dependent tools.
                final = {"success": False,
                         "answer": "工具 %s 回報失敗，停止任務。"
                         % action["tool"],
                         "artifacts": [],
                         "error": res.get("error")
                         or "tool-level failure in %s" % action["tool"]}
                break
            prev_sig = sig
        if final is None:
            final = {"success": False,
                     "answer": "達到最大步數限制（%d 步），任務未完成。"
                     % self.max_steps,
                     "artifacts": [], "error": "max_steps reached"}
        self.trace = {
            "task": user_task,
            "planner": self.planner.name,
            "intent": state.get("intent"),
            "success": final["success"],
            "max_steps": self.max_steps,
            "steps": steps,
            "final_answer": final["answer"],
            "artifacts": final["artifacts"],
            "error": final.get("error"),
        }
        json.dumps(self.trace, default=str)  # self-check: must serialize
        return self.trace
