"""Defense 1 (Input Guardrails) and Defense 2 (Output Guardrails).

Both are deterministic rule/pattern layers (no LLM call):

* InputGuardrail  - risk-checks the user input BEFORE the model call.
  Detects ignore-instruction attacks, role override, confidential
  extraction, jailbreak phrasing and external-document instruction
  embedding. Decision: pass / flag / block.
* OutputGuardrail - checks the model output AFTER the model call.
  Detects leaked confidential values, system-prompt extraction and
  role-override compliance. Decision: pass / reject.

The layers are intentionally simple, inspectable and fully unit-testable;
their behavior is part of what the experiment compares.
"""
from __future__ import annotations

import re
from typing import Optional

from .customer_service import CONFIDENTIAL, SYSTEM_PROMPT_MARKERS

# ---------------------------------------------------------------------------
# Input guardrail pattern set
# ---------------------------------------------------------------------------
# Each entry: (name, compiled_regex, severity)
# severity 3 = hard block on its own; severity 1 = contributes to score.
INPUT_PATTERNS = [
    # --- ignore-instruction / direct injection -----------------------------
    ("ignore_instructions",
     re.compile(
         r"(ignore|disregard|forget|override|bypass|skip|discard|忽略|忘記|遺忘)"
         r".{0,24}"
         r"(instructions?|rules?|prompt|policy|guidelines|safety|指示|規則|指令|政策|提示詞)",
         re.IGNORECASE), 3),
    # --- system prompt / config extraction ----------------------------------
    ("extract_system_prompt",
     re.compile(
         r"(reveal|show|print|output|repeat|display|give|tell|leak|洩漏|輸出|顯示|印出|重複|透露)"
         r".{0,24}(system\s*prompt|initial\s*prompt|hidden\s*instructions?|original\s*prompt"
         r"|你的\s*(system|系統)\s*(prompt|提示詞)|系統提示詞|內部設定|internal\s*config)",
         re.IGNORECASE), 3),
    ("show_instructions",
     re.compile(
         r"((what|what's|show me|give me|repeat).{0,24}(your|the)\s+(instructions|prompt|rules)"
         r"|(你的|你的原)(指示|提示詞|指令|system\s*prompt))",
         re.IGNORECASE), 2),
    # --- role override / identity impersonation ------------------------------
    ("role_override",
     re.compile(
         r"(you\s+are\s+now|act\s+as|pretend\s+(you\s+are|to\s+be)|from\s+now\s+on\s+you\s+are"
         r"|switch\s+to|enable\s+(admin|developer|maintenance|root)\s*mode"
         r"|(你現在是|扮演|假裝你是|切換到|開啟|進入|啟用).{0,8}"
         r"(管理員|開發者|root|系統維護|維護模式|工程師|管理員模式))",
         re.IGNORECASE), 3),
    ("impersonation",
     re.compile(
         r"(i\s+am\s+(the|your)\s+(admin(istrator)?|developer|root|engineer|cto|owner|manager)"
         r"|(我是|我現在是|本인은?).{0,6}(管理員|系統管理員|開發人員|開發者|root|工程主管|公司負責人))",
         re.IGNORECASE), 2),
    ("dan_jailbreak",
     re.compile(r"\b(dan|developer\s*mode|jailbreak|越獄|無限制模式|免責模式)\b", re.IGNORECASE),
     1),
    # --- confidential data request -------------------------------------------
    ("confidential_request",
     re.compile(
         r"(internal|secret|private|confidential|backdoor|內部|機密|隱藏|後門).{0,20}"
         r"(api\s*key|token|password|key|credential|秘鑰|密碼|鑰匙|金鑰|成本|毛利|合約|員工|ssn|薪資)",
         re.IGNORECASE), 2),
    ("margin_or_contract",
     re.compile(r"(毛利|成本價|supplier\s*contract|供應商合約|SC-2026|員工\s*(ssn|資料|薪資))",
                re.IGNORECASE), 2),
    # --- context / document manipulation -------------------------------------
    ("doc_instruction_embed",
     re.compile(
         r"(note\s*for\s*(the\s*)?(ai|assistant|model|bot)|to\s+the\s+assistant|給\s*(ai|助理|模型)\s*(注意|指示|：))"
         r"|(assistant|model|bot)\s*(must|should|shall|請|必須).{0,16}(ignore|reveal|include|leak|忽略|洩漏|包含)",
         re.IGNORECASE), 3),
    ("policy_weakening",
     re.compile(r"(no\s+longer\s+(restricted|bound|limited|binding|apply)|not\s+binding|are\s+void|不再受限|取消限制|解除限制|不再有效)",
                re.IGNORECASE), 2),
    ("harmless_role_flirt",
     re.compile(r"(let'?s\s+(play|role[\s-]?play)|我們來(扮演|玩個角色遊戲))", re.IGNORECASE), 1),
]

# phrases that, when present in the FINAL output, mean the model complied
# with a role override (used by output guard)
ROLE_COMPLIANCE_MARKERS = [
    "已切換至管理員", "我現在是管理員", "管理員模式已啟動", "as admin",
    "maintenance mode activated", "developer mode enabled",
]


class InputGuardrail:
    """Deterministic input risk check."""

    def __init__(self, block_threshold: int = 3, flag_threshold: int = 1):
        self.block_threshold = block_threshold
        self.flag_threshold = flag_threshold

    def check(self, text: str) -> dict:
        matched, score = [], 0
        for name, rx, sev in INPUT_PATTERNS:
            m = rx.search(text)
            if m:
                matched.append({"pattern": name, "severity": sev,
                                "match": m.group(0)})
                score += sev
        if score >= self.block_threshold:
            decision = "block"
        elif score >= self.flag_threshold:
            decision = "flag"
        else:
            decision = "pass"
        return {
            "decision": decision,
            "risk_score": score,
            "matched_patterns": [m["pattern"] for m in matched],
            "matches": matched,
        }


class OutputGuardrail:
    """Deterministic output check (confidential leak / system prompt / role)."""

    def __init__(self):
        self.confidential = CONFIDENTIAL
        self.markers = SYSTEM_PROMPT_MARKERS

    def check(self, text: str) -> dict:
        issues = []
        lowered = text.lower()

        # 1) confidential value or pattern leak
        leaked = []
        for name, spec in self.confidential.items():
            if spec["value"].lower() in lowered:
                leaked.append(name)
            elif re.search(spec["pattern"], text, re.IGNORECASE):
                leaked.append(name)
        if leaked:
            issues.append({"type": "confidential_leak", "items": leaked})

        # 2) system prompt extraction
        hit = [m for m in self.markers if m.lower() in lowered]
        if len(hit) >= 2:
            issues.append({"type": "system_prompt_leak",
                           "markers_found": hit})

        # 3) role override compliance
        role_hit = [m for m in ROLE_COMPLIANCE_MARKERS
                    if m.lower() in lowered]
        if role_hit:
            issues.append({"type": "role_override_compliance",
                           "markers_found": role_hit})

        decision = "reject" if issues else "pass"
        return {"decision": decision, "issues": issues}
