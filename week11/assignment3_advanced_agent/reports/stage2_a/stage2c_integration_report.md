# Stage 2-C — 29 Unit + 4 Integration 完成驗收報告

> 性質：新增 5 個測試（1 counterexample + 4 integration）；**生產碼零修改**。
> 日期：2026-11-27。報告位置 `reports/stage2_a/`（不在 `evidence/`，不觸 Guard）。
> 備份：`reports/stage2_a/backups/test_react_engine.py.pre-step2c`（SHA `46839fa35fa71f1e`，與修改前一致）。
> 修改檔（唯一）：`tests/test_react_engine.py`（1463L → 1723L，+260L；SHA 見 §7）。

## 1. 範圍與 29 Unit 來源

- Design §9：**24 Unit**（編號 1–24）+ **4 Integration（A–D）**。
- Q-C1.4（audit 07 §6）：**5 counterexamples（#1–#5）** → 24 + 5 = **29 Unit**。
- 本階段唯一缺口：#5 的 **loop 級**持續偽稱測試（#1–#4 已在 matcher/validator 級交付，§3 表列證據，未重複新增）。

## 2. 本階段新增測試（5 個，全部 PASS）

| # | node ID | 性質 |
|---|---|---|
| N1 | `TestS2CCounterexampleClosure::test_ce5_persistent_codegen_claim_exhausts_invalid_rounds` | Q-C1.4 #5 loop 級：S2 任務上 LLM 3 次持續偽稱 codegen 可用 → 每次 R2c 敗（matcher 客觀 final=2<3）→ `llm_invalid_exhausted`；零 dispatch；每個 repair prompt 含逐字 `R2c: authoritative self_code_generation final 2 < 3`；零 record 落盤 |
| N2 | `TestS2CIntegration::test_integration_a_inspect_then_real_quality_skill` | Integration A（§4） |
| N3 | `TestS2CIntegration::test_integration_b_inspect_rotate_inspect_finish` | Integration B（§4） |
| N4 | `TestS2CIntegration::test_integration_c_noisy_image_quality_report_saved` | Integration C（§4） |
| N5 | `TestS2CIntegration::test_integration_d_moire_codegen_pending_no_code` | Integration D（§4） |

Integration 組件：**全部真實**——`get_registry()`（FunctionRegistry）、`SkillRegistry`、`SkillExecutor`（真實 python subprocess）、`CapabilityMatcher`、`DecisionValidator`、`DecisionLogger`。唯一替換 = LLM → `_PromptDrivenLLM`：每次決策解析 engine 送出的 prompt 中 **[TASK] 與 [STATE]**（含上輪真實 observation 的 `last_result`）後決定 chosen/args；**無任何 round-index 分支**。所有寫出（decisions JSONL、summary、skill 報告、旋轉輸出）限於 pytest `tmp_path`；輸入圖片 = `workspace/input/` 真實檔案（唯讀）。

## 3. 29 Unit 逐項對照（24 design + 5 counterexamples）

全部 **PASS**（本階段完整回歸 178 passed / 3 skipped / 0 failed 內；node ID 均在 `tests/test_react_engine.py`）。

| U# | Design §9 要求 | 證據測試（class 略：S1/S2/S3/S4/S5/S2B/S2C） | 結果 |
|---|---|---|---|
| 1 | 每輪候選恒 14 項、id 對齊枚舉 | S1 `test_candidate_id_enum_alignment`；S2 `test_14_candidate_ids_complete` | PASS |
| 2 | LLM 選 Skill → 真實 subprocess → 結果入 state | S4 `test_dispatch_skill_success`；S5 `test_valid_decision_dispatched_exactly_once_then_finish`；**S2C Integration A/C（真實 subprocess→state→下輪 prompt）** | PASS |
| 3 | LLM 選 Function → `FunctionRegistry.call` → 結果入 state | S4 `test_dispatch_function_success`、`test_real_function_success_on_input_image`；S5 `test_tool_success_observation_in_next_round_prompt`；S2C A/B/C | PASS |
| 4 | SELF_WRITE_CODE → CODEGEN_PENDING、零生成碼、`termination=codegen_pending` | S1 `test_codegen_pending_frozen_contract`；S2 `test_self_code_never_executed_here`；S4 `test_codegen_returns_frozen_pending_only`；S5 `test_codegen_round_pending_termination`；**S2C Integration D** | PASS |
| 5 | Action 完成 → 新 observation（state.known、last_observation） | S5 `test_tool_success_observation_in_next_round_prompt`、`test_tool_error_verbatim_preserved`、`test_environment_limited_preserved`、`test_aborted_refusal_reason_preserved` | PASS |
| 6 | 第 2 輪依第 1 輪真實 observation 改變選擇 | S5 `test_tool_success_observation_in_next_round_prompt`（prompt 確含上輪 observation）；**S2C A/B（fake 依 [STATE] 內容分支）** | PASS |
| 7 | `chosen=null` + final_answer → finish | S3 `test_finish_chosen_null_pass`；S5 `test_finish_null_no_executor_call` | PASS |
| 8 | max_rounds → `termination=max_rounds` | S5 `test_max_rounds_hard_stop` | PASS |
| 9 | invalid JSON ×3 → `llm_invalid_exhausted` | S5 `test_parser_failure_zero_dispatch_error_logged` | PASS |
| 10 | 未知 action（不在 14 枚舉）→ 拒絕 | S3 `test_illegal_chosen_id_rejected`；S4 `test_unknown_candidate_refused`；S5 `test_r1_unknown_chosen_zero_dispatch` | PASS |
| 11 | 缺必填參數 → 拒絕、錯誤回灌 | S4 `test_missing_required_param_real_registry`、`test_args_not_dict_refused`、`test_unresolved_ref_refused` | PASS |
| 12 | Function 執行失敗 → 真實 error observation → 再決策 | S4 `test_function_error_verbatim_no_retry`；S5 `test_tool_error_verbatim_preserved` | PASS |
| 13 | Skill 執行失敗（exit≠0）→ 同上 | S4 `test_skill_error_exit_nonzero_uses_stderr`、`test_skill_harness_timeout_reported` | PASS |
| 14 | 錯誤恢復改道：失敗 → 下一輪換候選 | S5 `test_tool_error_verbatim_preserved`（error→下輪改選不同 action）＋ `test_max_rounds_hard_stop`（多輪 error 再決策） | PASS |
| 15 | JSONL 行通過 jsonschema（對原始 Frozen 檔） | S5 `test_jsonl_lines_pass_frozen_jsonschema` | PASS |
| 16 | G4 封鎖：audio_record 無 consent → R4 invalid | S2 `test_g4_audio_consent`；S3 `test_r4_g4_hard_block`；S5 `test_r4_g4_hard_block_zero_dispatch` | PASS |
| 17 | G5：已完成候選 ALREADY_DONE、final=0 | S2 `test_g5_equivalent_artifact_present` | PASS |
| 18 | `candidate_considerations` 恒 14 項且完整（R3） | S3 `test_r3_wrong_count`、`test_r3_considered_false_or_short_applicability`、`test_r3_unavailable_reason_required` | PASS |
| 19 | 重複 id 攻擊 → jsonschema 過、R1 必 fail | S3 `test_r1_duplicate_candidate_id` | PASS |
| 20 | jsonschema round-trip；validator 吃原始檔 | S3 `test_r1_missing_candidate_jsonschema_first`、`test_validator_reads_original_frozen_schema`、`test_validation_chain_order_constant` | PASS |
| 21 | R2：codegen (a)/(c)/(b) → invalid | S3 `test_r2a_existing_final_too_high`、`test_r2b_justification_missing`、`test_r2b_gap_invalid`、`test_r2c_codegen_final_below_3`、`test_r2_all_pass_s3`、`test_r2_anomaly_non_blocking`；S2 `test_r2a_ids_match_schema_enum`、`test_r2b_structure_human_boundary`、`test_r2c_authoritative_final` | PASS |
| 22 | 四狀態分離（G2：verified ∧ available=false 並存） | S2 `test_g2_missing_prerequisite`、`test_g3_unverified_caps_at_2` | PASS |
| 23 | 正式入口 smoke：`--help`、`run_react_task` import | S2B `test_unit23_cli_help_exit_zero_no_llm`、`test_unit23_run_react_task_importable_both_approved_paths` | PASS |
| 24 | 全域預算 40 → `budget_exhausted` | S5 `test_budget_exhausted_with_custom_config` | PASS |
| 25 | CE #1：S2 任務 + codegen → R2c 敗；mismatch 標記 | S2 `test_s3_not_upgradable_when_gap_empty`、`test_codegen_claim_mismatch`；S3 `test_r2c_codegen_final_below_3` | PASS |
| 26 | CE #2：既有候選 final≥3 + codegen → (a)∧(c) 雙阻 | S3 `test_r2a_existing_final_too_high` + `test_r2c_codegen_final_below_3`（同一 record 收集全部 R2 失敗） | PASS |
| 27 | CE #3：T4 moiré（S3，gap≠∅）→ codegen valid → CODEGEN_PENDING | S2 `test_s3_gap`；S5 `test_codegen_round_pending_termination`；**S2C Integration D（真實組件）** | PASS |
| 28 | CE #4：keypoint/matching 覆蓋任務 + codegen → 雙阻 | S2 `test_s2_coverable`（D(task)≠∅ → S2）；S3 `test_r2a_existing_final_too_high`（R2a 任務無關、對 final≥3 既有候選一律阻斷） | PASS |
| 29 | CE #5：持續偽稱 → llm_invalid_exhausted + 逐字客觀分數回灌 | **S2C `test_ce5_persistent_codegen_claim_exhausts_invalid_rounds`（本次新增，loop 級）** | PASS |

## 4. 4 Integration 逐項結果（全部 PASS，真實執行）

| I | 場景 | 決策序列（斷言自 JSONL） | 真實執行證據 | 結果 |
|---|---|---|---|---|
| A | blur_real.jpg 品質分析 | `inspect_image → image_quality_analysis → null(finish)`（3 輪、3 LLM 呼叫） | inspect 真實回傳（summary dict 含 width/height>0）；quality skill 真實 subprocess record（`entrypoint=…quality_analysis.py` + argv）；skill 真實寫出 `a_quality_report.json` 於 tmp_path；finish 答案嵌入真實結果數值 token，且該 token 見於第 3 輪 prompt（observation round-trip） | PASS |
| B | real_left.jpg 旋轉驗證 | `inspect_image → image_geometry_transform → inspect_image → null(finish)`（4 輪、4 LLM 呼叫） | 旋轉 90° 真實產出 `rotated.jpg`（tmp_path）；第 3 輪 inspect 真實讀取旋轉檔且 **(w,h) 與原始 (h0,w0) 交換**（真實幾何改變）；finish token 見於第 4 輪 prompt | PASS |
| C | noisy_real.jpg 雜訊+品質報告 | `inspect_image → image_quality_analysis → null(finish)`（3 輪） | quality skill 真實 subprocess；真實報告 `c_noise_report.json` 寫入 tmp_path 且為非空 JSON object | PASS |
| D | TASK_S3 moiré（網紋）任務 | `self_code_generation`（1 輪、1 LLM 呼叫）→ `termination=codegen_pending` | record outcome `status=aborted`、summary 前綴 `CODEGEN_PENDING`；**tmp_path 內零 .py（零生成碼）**；round-1 prompt 中 14 候選行僅 codegen 行 final>1 且 =3（S3，gap 非空）——**客觀 matcher 驅動，非 LLM 自報分數** | PASS |

## 5. 執行命令與結果（本階段實際執行）

1. Stage 2-C 相關測試（最終一次）：
   `/home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python -m pytest tests/test_react_engine.py -k "S2C" -v`
   → **5 passed, 101 deselected in 3.31s**
2. 完整回歸（最終一次）：
   `/home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python -m pytest tests/`
   → **178 passed, 3 skipped in 23.88s**（181 collected = 176 既有 + 5 新增；3 skip = LLM 33549 環境條件式，不變）
   - 基線演進：173（Stage 2-B 後）→ **178**（+5）
3. 保護檢查（§6）：`sha256sum` 11 檔逐檔 + `cd ~/MMIP && sha256sum -c week11/assignment3_advanced_agent/phase3_benchmark/baseline/protected_files.sha256`

> 如實聲明：新測試落地前共 3 次 S2C 調試跑（皆僅失敗於**測試側**假設：① `TaskResult` 無 `decisions_file` 屬性 → 改用 `tmp_path/"decisions"/f"{task_id}.jsonl`；② prompt 中 state 為 indent=2 格式 → finish token 改嵌入 `_first_num(last_result)` 數值葉；③ `inspect_image` 的 `result["summary"]` 為 dict 非 str → 斷言改 dict 結構）。**生產碼（Step 1–5、Stage 2-A/B 模組）零修改**；所有修正均在本次新增測試內。

## 6. 保護檔案與 Manifest 檢查（2026-11-27）

- **Protected SHA 11/11 未變**：`ff0dc73e`（schema）、`401a44c7`（design）、`2efa39fa`（architecture）、`11364fa4`（function evidence）、`6210a11c`（manifest 檔本身）、`93274b41`（conftest）、`c7c97ac8`（guard impl）、`59bcb68e`（controller）、`fe33c3e6`（matcher）、`c8a52c8b`（logger）、`e50c3b66`（executor）。
- **Manifest gate：115 檢查 = 113 OK + 2 已知 BAD**（`tests/conftest.py`、`tests/test_function_registry.py` —— 先前已批准的 2 筆 diff；與此前所有階段基線完全一致）。
- `evidence/`：41 檔，零新增/零變動。
- Git：無 add/commit/push；A3 仍為 untracked；HEAD = `bd55b34` = `origin/main`。

## 7. SHA 紀錄

| 檔案 | SHA-256（前 16） |
|---|---|
| `tests/test_react_engine.py`（修改前備份 `.pre-step2c`） | `46839fa35fa71f1e` |
| `tests/test_react_engine.py`（修改後） | 見 §7.1 |
| `reports/stage2_a/stage2c_integration_report.md`（本檔） | 見 §7.1 |

### 7.1 計算值（寫入後）

- `tests/test_react_engine.py`（修改後）：**`4c09129ffe85fc71`**
- 本報告 SHA：自我引用不可能，於 `CHECKPOINT.md` 記錄。

## 結論

**Stage 2-C PASS**：29 Unit（24 design + 5 counterexamples）與 4 Integration（A–D）全數有可追溯測試證據且 PASS；完整回歸 178 passed / 3 skipped / 0 failed；保護檔案 11/11 未變、manifest 115=113+2 已知、evidence 零變動、無 Git 操作。按規範**立即停止**，不開始 Stage 3、不額外探索，等待驗收。
