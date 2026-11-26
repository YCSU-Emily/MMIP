"""Tests for the Phase 4 ReAct agent (rule-based planner v1).

Verifies the agent ACTUALLY selects different tools for different tasks
(not a fixed F1->F8 pipeline), that failures are observed honestly, that
all tool calls go through the registry, and that the execution trace is
JSON-serializable. Synthetic images only; no network, no GPU.
"""

import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from src.agent import Planner, ReActAgent, RuleBasedPlanner, classify_task
from src.tool_registry import ToolRegistry


def _scene(w=720, h=520, seed=77):
    rng = np.random.default_rng(seed)
    img = rng.integers(60, 255, (h, w, 3), dtype=np.uint8)
    for _ in range(24):
        x, y = int(rng.integers(0, w - 50)), int(rng.integers(0, h - 50))
        cv2.rectangle(img, (x, y), (x + 50, y + 35),
                      tuple(int(v) for v in rng.integers(50, 255, 3)), -1)
    return img


class _UnknownToolPlanner(Planner):
    name = "test-unknown"

    def plan(self, state, task):
        return {"thought": "test", "rule": "test",
                "action": {"tool": "no_such_tool", "arguments": {}},
                "final": None}


class _MissingParamPlanner(Planner):
    name = "test-missing"

    def plan(self, state, task):
        return {"thought": "test", "rule": "test",
                "action": {"tool": "inspect_image", "arguments": {}},
                "final": None}


class ReActAgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_agent_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        scene = _scene()
        self.img1 = scene[0:260, 0:340].copy()
        self.img2 = scene[90:350, 70:410].copy()
        self.p1 = os.path.join(self.tmp, "photo1.png")
        self.p2 = os.path.join(self.tmp, "photo2.png")
        cv2.imwrite(self.p1, self.img1)
        cv2.imwrite(self.p2, self.img2)

    def _agent(self, **kw):
        return ReActAgent(work_dir=self.tmp, **kw)

    # Test 1: initialization
    def test_initialization(self):
        reg = ToolRegistry()
        agent = ReActAgent(registry=reg, max_steps=7)
        self.assertIs(agent.registry, reg)          # registry injected
        self.assertEqual(agent.max_steps, 7)        # max steps set
        self.assertEqual(agent.max_retries, 1)
        self.assertEqual(agent.planner.name, "rule-based")
        self.assertIsNone(agent.trace)              # clean initial state
        with self.assertRaises(ValueError):
            ReActAgent(max_steps=0)
        with self.assertRaises(ValueError):
            ReActAgent(max_retries=-1)

    # Test 2: tool selection — inspect task picks ONLY inspect_image
    def test_inspect_task_selects_inspect_only(self):
        agent = self._agent()
        trace = agent.run("請幫我檢查這張圖片的尺寸與影像資訊: %s" % self.p1)
        json.dumps(trace)
        self.assertTrue(trace["success"], trace["error"])
        self.assertEqual(trace["intent"], "inspect")
        tools = [s["action"]["tool"] for s in trace["steps"]]
        self.assertEqual(tools, ["inspect_image"])  # no stitch pipeline
        obs = trace["steps"][0]["observation"]
        self.assertTrue(obs["success"])
        self.assertEqual(obs["result"]["status"], "ok")
        self.assertEqual(obs["result"]["summary"]["width"], 340)

    # Test 3: full stitch task — real pipeline through the registry
    def test_full_stitch_task(self):
        agent = self._agent()
        trace = agent.run(
            "請將這兩張照片拼接成一張 Panorama，並評估結果及儲存所有產物: "
            "%s 和 %s" % (self.p1, self.p2))
        json.dumps(trace)
        self.assertTrue(trace["success"], trace["error"])
        self.assertEqual(trace["intent"], "stitch")
        tools = [s["action"]["tool"] for s in trace["steps"]]
        for t in ("acquire_photo_pair", "inspect_image", "detect_keypoints",
                  "match_features", "estimate_homography", "stitch_images",
                  "evaluate_stitch", "save_artifacts"):
            self.assertIn(t, tools, tools)
        # data handoff: F4 received the real F3 descriptors
        f4 = next(s for s in trace["steps"]
                  if s["action"]["tool"] == "match_features")
        self.assertGreater(len(f4["action"]["arguments"]["descriptors1"]), 0)
        # F6 produced a real panorama file
        f6 = next(s for s in trace["steps"]
                  if s["action"]["tool"] == "stitch_images")
        pano_path = f6["observation"]["result"]["panorama_path"]
        self.assertTrue(os.path.isfile(pano_path))
        self.assertIsNotNone(cv2.imread(pano_path))
        # F8 artifacts really exist
        f8 = next(s for s in trace["steps"]
                  if s["action"]["tool"] == "save_artifacts")
        self.assertGreaterEqual(len(f8["observation"]["result"]["saved_files"]),
                                3)
        for p in trace["artifacts"]:
            self.assertTrue(os.path.isfile(p), p)
        # every step's observation kept its tool name + success flag
        for s in trace["steps"]:
            self.assertEqual(s["observation"]["tool_name"],
                             s["action"]["tool"])

    # Test 4: task branching — evaluate-only never runs the stitch pipeline
    def test_evaluate_only_task(self):
        pano = os.path.join(self.tmp, "existing_pano.png")
        cv2.imwrite(pano, self.img1)
        agent = self._agent()
        trace = agent.run("請評估這個已產生的 Panorama: %s" % pano)
        json.dumps(trace)
        self.assertTrue(trace["success"], trace["error"])
        self.assertEqual(trace["intent"], "evaluate")
        tools = [s["action"]["tool"] for s in trace["steps"]]
        self.assertEqual(tools, ["evaluate_stitch"])
        for forbidden in ("acquire_photo_pair", "detect_keypoints",
                          "match_features", "estimate_homography",
                          "stitch_images", "save_artifacts"):
            self.assertNotIn(forbidden, tools)
        self.assertIn("quality_pass", trace["steps"][0]["observation"]
                      ["result"])

    # Test 5: tool failure — observed, not faked, no dependent tools
    def test_tool_failure_not_faked(self):
        reg = ToolRegistry()
        reg.register({"name": "inspect_image", "description": "always fails",
                      "callable": lambda image, source_path=None: {
                          "status": "error", "success": False,
                          "error": "Synthetic failure"},
                      "parameters": {"image": {"type": "image",
                                               "required": True,
                                               "description": "x"}},
                      "returns": "dict"})
        agent = self._agent(registry=reg)
        trace = agent.run("請幫我檢查這張圖片的尺寸與影像資訊: %s" % self.p1)
        json.dumps(trace)
        self.assertFalse(trace["success"])
        self.assertEqual(len(trace["steps"]), 1)   # no dependent tools ran
        obs = trace["steps"][0]["observation"]
        self.assertTrue(obs["success"])            # the call executed...
        self.assertFalse(obs["result"]["success"])  # ...but failure is kept
        self.assertIn("Synthetic failure", trace["error"])

    # Test 6: max_steps — never more than N actions
    def test_max_steps_limit(self):
        agent = self._agent(max_steps=3)
        trace = agent.run("請將這兩張照片拼接成一張 Panorama: %s 和 %s"
                          % (self.p1, self.p2))
        self.assertEqual(len(trace["steps"]), 3)
        self.assertFalse(trace["success"])
        self.assertEqual(trace["error"], "max_steps reached")

    # Test 7: unknown tool — registry refuses, agent records the error
    def test_unknown_tool_refused(self):
        agent = self._agent(planner=_UnknownToolPlanner())
        trace = agent.run("任意任務")
        json.dumps(trace)
        self.assertFalse(trace["success"])
        obs = trace["steps"][0]["observation"]
        self.assertFalse(obs["success"])
        self.assertIn("unknown tool", obs["error"])
        self.assertIn("unknown tool", trace["error"])
        self.assertLessEqual(len(trace["steps"]), 2)  # bounded retry, then stop

    # Test 8: missing required parameter — schema validation enforced
    def test_missing_parameter_refused(self):
        agent = self._agent(planner=_MissingParamPlanner())
        trace = agent.run("任意任務")
        json.dumps(trace)
        self.assertFalse(trace["success"])
        self.assertIn("missing required parameter", trace["error"])
        self.assertIn("image", trace["error"])
        self.assertFalse(any(s["observation"].get("result")
                             for s in trace["steps"]))  # nothing executed

    # Test 9: execution trace — structure, order, JSON serialization
    def test_execution_trace_structure(self):
        agent = self._agent()
        trace = agent.run("請幫我檢查這張圖片的尺寸與影像資訊: %s" % self.p1)
        self.assertEqual(trace["task"], "請幫我檢查這張圖片的尺寸與影像資訊: %s"
                         % self.p1)
        self.assertEqual(trace["planner"], "rule-based")
        self.assertEqual(len(trace["steps"]), 1)
        for i, s in enumerate(trace["steps"], start=1):
            self.assertEqual(s["step"], i)          # correct order
            self.assertTrue(s["thought"].strip())   # Thought present
            self.assertIn("tool", s["action"])      # Action present
            self.assertIn("arguments", s["action"])
            self.assertIn("success", s["observation"])  # Observation present
            self.assertIn("result", s["observation"])
            self.assertIn("error", s["observation"])
        self.assertTrue(trace["final_answer"])
        raw = json.dumps(trace)  # JSON serialization succeeds
        self.assertIn("inspect_image", raw)

    # Test 10: different tasks select different tools (autonomy check)
    def test_task_dependent_tool_selection(self):
        pano = os.path.join(self.tmp, "pano3.png")
        cv2.imwrite(pano, self.img1)
        t_inspect = self._agent().run(
            "請幫我檢查這張圖片的尺寸與影像資訊: %s" % self.p1)
        t_stitch = self._agent().run(
            "請將這兩張照片拼接成一張 Panorama，並評估結果及儲存所有產物: "
            "%s 和 %s" % (self.p1, self.p2))
        t_eval = self._agent().run(
            "請評估這個已產生的 Panorama: %s" % pano)
        s_i = {s["action"]["tool"] for s in t_inspect["steps"]}
        s_s = {s["action"]["tool"] for s in t_stitch["steps"]}
        s_e = {s["action"]["tool"] for s in t_eval["steps"]}
        self.assertEqual(s_i, {"inspect_image"})
        self.assertEqual(s_e, {"evaluate_stitch"})
        self.assertGreaterEqual(len(s_s), 6)
        # the three tasks are pairwise different
        self.assertNotEqual(s_i, s_s)
        self.assertNotEqual(s_i, s_e)
        self.assertNotEqual(s_s, s_e)
        # and the branch cuts are real: no pipeline tools outside their task
        self.assertNotIn("stitch_images", s_i)
        self.assertNotIn("acquire_photo_pair", s_e)
        self.assertNotIn("detect_keypoints", s_e)

    # Test 11: re-run a specified step for known inputs
    def test_known_inputs_rerun_step(self):
        pano = os.path.join(self.tmp, "known_pano.png")
        cv2.imwrite(pano, self.img2)
        agent = self._agent()
        trace = agent.run("對已知輸入重新執行評估步驟",
                          known_inputs={"panorama": pano})
        json.dumps(trace)
        self.assertTrue(trace["success"], trace["error"])
        tools = [s["action"]["tool"] for s in trace["steps"]]
        self.assertEqual(tools, ["evaluate_stitch"])
        self.assertIn(pano, trace["steps"][0]["action"]["arguments"]
                      ["stitch_result"])


if __name__ == "__main__":
    unittest.main()
