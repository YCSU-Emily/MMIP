# Assignment 3 — Final Evidence Freeze & Submission Audit

日期：2026-11-27 ｜ 模式：**唯讀**（盤點、核對、對照；零修改、零重跑、零生成碼執行）
工作目錄：`~/MMIP/week11/assignment3_advanced_agent/`
Git HEAD：`bd55b34766df96ff6154599a79139070e5f4a253`（＝origin/main，A2 docs commit）

---

## 1. 評分規準對照表（老師作業三）

| # | 評分項（分值） | 狀態 | 實作位置 | 主要證據路徑 |
|---|---|---|---|---|
| 1 | 設計 2 個 Agent Skills（6 分） | **PASS** | `skills/image_quality_analysis/`、`skills/image_geometry_transform/`（SKILL.md＋scripts） | `evidence/p1b_agent_skill_test/`（5 組 A–E 真實 LLM 測試＋summary＋run_log）、`evidence/skill_registry_list.json`（2 條）、`reports/assignment3_skills_image_presentation.md`（SHA `40ae7542f8fc1e5a`） |
| 2 | 影像處理任務（4 分，至少用 1 Skill、可展示） | **PASS** | P1-B agent 驅動任務（真實 LLM 決策）＋兩 Skill 全量輸出 | `evidence/p1b_agent_skill_test/`、`evidence/skill1_outputs/`（4 JSON 品質報告）、`evidence/skill2_outputs/`（5 JPG 幾何輸出）、`workspace/output/pytest/p1b_20261127_004010_d713/`（test_A 報告＋test_B rot90.jpg）、截圖 01–06 |
| 3 | 自行撰寫程式碼（10 分） | **PARTIAL** | 10 段 Pipeline：`codegen_pipeline/`（generator／validator／executor／verifier）＋實驗 run `workspace/output/codegen_demo/run_20261127_215446/`＋批准重跑 `stage9_10_approved_rerun_20261127/` | 見 §3（已完成／未完成分層）與 §4（三次失敗客觀結論） |
| 4 | REACT 展開（5 分）：每次決策從 2 Skills＋11 Functions＋Self-Code（14 候選）中選擇，含原因／Action／Observation／下一輪 | **PASS** | `erixnet_a3/react/`（capability_matcher／decision_logger／react_executor／react_agent） | `workspace/output/react_demo/run2_*/react_*.jsonl`（12 輪×14 候選）、`run3_*/react_*.jsonl`（1 輪×14 候選，選中 codegen）、`reports/assignment3_react_decision_evidence.md`（SHA `f56a52771d9b893e`） |
| 5 | 決策證據（5 分，進階） | **PASS** | 同上（decision／validator／observation 鏈＋原始 LLM 內容） | 各 run `react_trace.jsonl`（原始 prompt/response）、`run3_log.txt`、`demo_report.md`、decision evidence 報告 |

**Self-Code 10 分細項狀態（老師五段要求）**：

| 老師要求段 | 狀態 | 證據 |
|---|---|---|
| ① 閱讀已存在的 Skills | **PASS** | `stages/stage_02_*.json`（2 Skills 讀取＋SHA） |
| ② 發現 Skills 無適合程式碼 | **PASS** | `stages/stage_05_capability_gap.json`（SHA `22c1ff5b49e07ed2`；11F+2S 全 final=0、codegen=3、gap=True） |
| ③ 自行決定需撰寫程式碼 | **PASS** | Stage 5 gap 判定＋Run 3 實際選中 Self-Code（`self_code_justification` 在案） |
| ④ 使用 LLM 生成 Python | **PASS** | `codegen_attempt_{1,2}/`（2 次、2 組獨特代碼 `ff44bdb5…`／`c688547e…`、tokens 6948/5529、is_real=true）＋`stage_07_codegen.json`（SHA `814e81685f3a4ba3`） |
| ⑤ 將生成碼用於自行設計的影像任務 | **NOT VERIFIED** | 21:54 兩次＋批准重跑一次＝**3 次 seccomp errno=22（exit 77，fail-closed，零執行）**；Stage 10 全數 SKIPPED。生成碼完整對應任務（FFT notch moiré 移除，I/O＝input.png→output.png）但**從未成功執行** |

---

## 2. 八項唯讀核對結果（本次實測）

1. **Skills＋測試** ✅ — 4 個檔案 SHA 與已驗收紀錄一致：SKILL.md `8ed50b48a5b8dab0`／`7fa2f06d5ee19081`，scripts `0ecd0403fda6e1f1`／`b536abb16cf5940b`；P1-B 5 組（A 品質選擇／B 幾何選擇／C 無效 Skill／D 無效 JSON／E 執行失敗）＋`summary.json`（5 groups）＋`run_log.txt`；registry 2 條。
2. **影像輸出** ✅ — 4 份真實照片品質報告（blur/lowlight/noisy/real_left）、5 份幾何輸出 JPG（aligned/crop/perspective_shear/resize/rotate）、P1-B 任務產出（test_A 報告＋test_B rot90）。evidence/ 共 41 檔。
3. **11 Functions** ✅ — `evidence/function_registry_list.json`＝11 條；`functions_inspected.json`（21:54 run Stage 4 輸入）＝11 條；`tests/test_function_registry.py`＋3 個相關測試檔在案；測試套件紀錄 178 passed / 3 skipped（本階段唯讀未重跑）。Function 使用證據：14 候選結構中 `function:11` 每輪在場（見下項）。
4. **REACT Run 1–3** ✅（附 1 缺漏，見 §6 問題 1）—
   - Run 2：12 輪，**每輪恰 14 候選**，類型 `{skill: 2, function: 11, codegen: 1}`，12 次選擇全數記錄（12×skill）。
   - Run 3：1 輪，14 候選同構，**選擇＝codegen（Self-Code）**，含 `self_code_justification`（「No existing skill covers frequency-domain (FFT) filtering…」）與 `self_code_gap`。
   - Run 1：raw LLM trace（`react_trace.jsonl`，3 次呼叫）＋summary（`termination: llm_invalid_exhausted`，如實）；其 summary 引用的 per-round decisions 檔案缺失（§6 問題 1）。
5. **Self-Code 證據鏈** ✅ — 21:54 run：stage_05–10 JSON＋attempt 紀錄＋沙箱目錄（SHA 鏈：`sandbox_run_attemptN/generated_code.py` ≡ `codegen_attempt_N/generated_code.py`）；批准重跑：`stage9_10_approved_rerun_20261127/`（pre_check／stage_09／stage_10／execution_record／原始 stdout/stderr／沙箱快照，全部 SHA 在 execution_record.json）。
6. **三次 errno=22 無成功偽標** ✅ — 逐檔檢查：21:54 stage_09 `status: failed`（attempt1/2 各 `ok: false, exit_code: 77, seccomp_installed: false`，stderr 含 `errno=22`）；21:54 stage_10 `skipped_codegen_failed`；phase_c_report `failed_codegen`；批准重跑 stage_09 `failed`（同參數）＋stage_10 `skipped_stage9_failed`。**全部 sandbox 條目 `ok` 均非 true（掃描結果：NONE）**。
7. **README＋截圖＋索引** ✅ — README 33,624 bytes（SHA `6e5baae658418b70`，11 節完整、Self-Code 四層狀態表如實）；截圖 01–11 共 11 張 PNG 全數存在（01/02 Skills、03–06 影像、07/08/09/10 REACT、11 Pipeline 停止點）；最終證據索引（SHA `775669872b5c22b0`）與五份評估/盤點報告 SHA 全部復核一致。
8. **Git** ✅ — HEAD `bd55b34`＝origin/main；A3 全目錄 untracked（1,009 檔，779 MB）；repo 內**零 tracked 檔案被修改**（status 僅 1 行 `?? week11/assignment3_advanced_agent/`）；`__pycache__`／`.pytest_cache` 已被 gitignore。

---

## 3. Self-Code：已完成 vs 尚未完成

**已完成（有完整證據）**
- 能力缺口判定（11 Functions＋2 Skills 逐一檢查，gap=True，自述理由在案）
- 自主選擇 Self-Code（Stage 5＋Run 3 實選）
- LLM 真實生成 ×2（本地開源 Qwen3.8-27B-UD-Q4_K_M，temperature 0.0，2 組獨特代碼、SHA 鏈完整）
- AST 靜態安全檢查 ×2（0 violation）
- 生成碼與任務對應性（FFT notch moiré 移除；明確 I/O；測試資產＝clean 參考＋moiré 輸入＋兩組已知頻率參數；驗證門檻預定義：頻帶能量降幅 ≥60%＋PSNR 不劣化）
- 安全 Sandbox 完整實作（142-syscall EPERM＋openat USER_NOTIF 寫入面限定＋RLIMIT＋fail-closed）——**代碼層完成**

**尚未完成（NOT VERIFIED，永久如實標註）**
- CODE_EXECUTED：3 次 seccomp filter 安裝失敗（errno=22）→ guard fail-closed 拒執行 → 零輸出
- CODE_VERIFIED：Stage 10 全數 SKIPPED（無輸出可驗證）

---

## 4. Stage 9 三次失敗的客觀結論

1. **三次 stderr 逐字相同**：`prctl(PR_SET_SECCOMP, NEW_LISTENER) failed: errno=22` → `refusing to run target without filter` → exit 77（批准重跑 stderr 與 21:54 兩次經比對**逐位元一致**）。
2. **失敗 1–2（21:54）**使用沙箱快照 guard，其 L108 為已知無效編碼 `_BPF_JEQ_K = 0x50`（BPF_JA，STEP3 已確認「無效 opcode → verifier 拒絕 → EINVAL」根因類別）→ 與已確認根因類別相容。
3. **失敗 3（批准重跑）**使用工作樹修正版 guard（`0x15`，SHA `3abc0c2a…`，執行前後一致）→ **仍 errno=22**。⇒ **編碼修正是必要但不充分**；「21:54 失敗純因 0x50」之假說**不被第 3 筆證據支持**。
4. **殘差差異兩邊界**（既有＋新證據）：合成 N×JEQ program（prctl flags=0、**無** NEW_LISTENER）至 402 指令安裝**通過**；真實 147 指令＋**NEW_LISTENER** 安裝**被拒**；核心 `actions_avail` 列有 `user_notif`；「乾淨編碼 147 指令＋flags=0」組合未測試。殘差候選（NEW_LISTENER/user-notification 路徑 vs 真實 jt/k 內容）**未定位，依裁定不追**。
5. **未將任何一次失敗標示為成功**（§2-6 掃描為 NONE）；三次紀錄全部保存於原始位置，零覆寫。

---

## 5. README 與 Demo 截圖完整性

- README：11 節（Overview／對照表／架構／Skills／影像任務／Functions／Self-Code／REACT／Verification／How to Run／Limitations）全數在位；§7.4 四層狀態表（生成 PASS／AST PASS／Sandbox 執行 FAIL errno=22 NOT VERIFIED／Stage 10 SKIPPED）與 §13 限制節如實；無殘留 TODO；本階段零修改。
- 截圖 01–11：11/11 存在，與 README 引用一一對應；01/02 為 P1-B 真實 LLM 決策圖（SHA 標註），11 為 Pipeline 停止點忠實呈現（非成功畫面）。
- 證據索引：最終版（`assignment3_final_evidence_index.md`，SHA `775669872b5c22b0`）為交付導讀；早期版（`bc3506e5df01a7b2`）保留為歷史。

---

## 6. Git 提交前注意事項

1. **體積**：A3 全目錄 779 MB，其中 `workspace/` 736 MB（大量 pytest artifacts，含数十份 12.6 MB 的 `a3_phase2_panorama.png` 重複副本）。**不建議整目錄直接提交**；建議在 A3 根加 `.gitignore`（如 `workspace/output/pytest/`）或僅提交：源碼（`erixnet_a3/`、`codegen_pipeline/`、`skills/`、`tests/`、`scripts/`）＋`reports/`＋`docs/assignment3/`＋`evidence/`＋`README.md`（約 <20 MB 量級）。
2. 本專案無任何 tracked 檔案被修改，A3 為**全新分支內容**；建議獨立 branch 提交，避免混入 A2 歷史。
3. `__pycache__`／`.pytest_cache` 已被 ignore；提交前再確認無 venv／大型 binary 殘留。
4. protected manifest 中 2 個 FAILED 檔（`conftest.py`、`test_function_registry.py`）為 P1-B 有意變更（已在案），提交時按現值提交。
5. **在人工驗收前不執行任何 git add/commit/push**（本階段凍結條款）。

---

## 7. 發現的問題與建議（僅列出，未修復）

| # | 問題 | 影響 | 建議 |
|---|---|---|---|
| 1 | Run 1 的 per-round decisions 檔案缺失：summary 指向 `decisions/react_20261127T171529.jsonl`，但 `decisions/` 為空目錄 | 低（Run 2/3 為 ReAct 5 分主要證據且完整；Run 1 定位為「LLM 截斷 honest failure」輔助紀錄，其 raw trace 在案） | 如需補齊，需在獲准環境重跑 Run 1 型任務並保留 decision logger 輸出；本次不為 |
| 2 | A3 體積 779 MB（workspace/ 736 MB artifacts） | 提交時 repo 膨脹 | 見 §6-1 的 ignore/選擇性提交建議 |
| 3 | 交付文件（README §7.4、最終證據索引）書寫於批准重跑之前，記載「2 次 exit 77」；實際在案紀錄已為 **3 次**（批准重跑新增第 3 筆） | 低（失敗結論不變、狀態不變；屬文件時點差） | 人工驗收時一併核准後，可將 README/索引的「2 次」更新為「3 次（含 2026-11-27 批准重跑，stderr 逐字相同）」並補列 `stage9_10_approved_rerun_20261127/` 證據路徑；依停止條件本次未改 |
| 4 | `workspace/output/react_demo/decisions/` 空目錄（decision logger 副產物） | 無 | 提交前可刪或保留（無害） |
| 5 | 截圖目錄含 2 個圖形生成腳本（`make_demo_figures.py`、`make_evidence_figures.py`） | 無（屬展示材料重現工具） | 一併提交即可 |

---

## 8. 本階段新增檔案

| 檔案 | SHA-256（前 16） |
|---|---|
| `reports/assignment3_submission_freeze_audit.md`（本報告） | `be4b866eb07b0d81`（自我引用行嵌入前之版本；嵌入後最終版以 `sha256sum` 重算為準） |

本階段**僅新增本報告一份**，未修改任何既有檔案（README SHA 前後一致 `6e5baae658418b70`；evidence/ 41 檔零變動；21:54 run 與批准重跑目錄零變動；Git HEAD 不變）。

---

*狀態維持：CODE_GENERATED PASS ／ CODE_VALIDATED PASS ／ CODE_EXECUTED NOT VERIFIED（3×errno=22）／ CODE_VERIFIED NOT VERIFIED。*
*審計完成，停止，等待人工驗收。*
