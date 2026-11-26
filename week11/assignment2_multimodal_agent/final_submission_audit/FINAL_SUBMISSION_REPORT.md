# EriXNet Assignment 2 — Final Submission Audit Report

**Date:** 2026-11-26 · **Scope:** 交件前全面稽核（rubric 對應、README、證據、core 完整性、GitHub 提交）
**Principle:** 以實際程式碼、測試結果、截圖、執行紀錄為唯一依據；不將未執行寫成 PASS、不將 2/3 寫成 3/3、不將合成音當真人音。

---

## A. Assignment Rubric Audit

### A1. 基礎 — 至少 3 個影像處理 Function（3 分）

- **判定：PASS**
- 實際存在 8 個 Function（`src/tools/`），`ToolRegistry.list_tools()` 實測回傳 8 個（非僅 README 宣稱）。
- 實際呼叫與回傳證據（真實照片對直接執行凍結 Function，輸出與 Agent E2E 一致）：
  - `screenshots/functions/function_outputs_real_pair.json`（F2×2、F3×2、F4、F5、F6、F7 實際回傳）
  - `screenshots/functions/f3_keypoints_input_A.png`（1500 ORB 點視覺化）
  - `screenshots/functions/f4_matches_A_B.png`（116 good matches 連線圖）
  - 另有 Agent 正式執行紀錄（JSONL 內 tool_execution events）。
- 每個 Function 的用途/參數/輸出於 README §5 表格說明。
- **缺口：無**（F1 下載流程與 F8 存檔有獨立單元測試；E2E 以 known_inputs 注入照片，已於 README §6 說明原因）。

### A2. 基礎 — ReAct + 8 Functions（7 分）

- **判定：PASS**
- 8/8 註冊（registry 單一來源，實測）。
- ReAct 迴圈（Reason→Action→Observe→Next）由 `ReActAgent` 執行；**誠實標明：目前決策核心為 Rule-based v1 planner（非 LLM 自主推理）**——LLM planner 介面與 Qwen 骨架保留、未冒充已實作。
- 完整 Image Stitching 任務紀錄（Agent 選工具→執行→觀察→下一步）：
  - `screenshots/voice/react_trace_human_zh_natural.jsonl`（17 events 原始 JSONL）
  - `screenshots/voice/react_trace_excerpt.json`（task_id + 狀態機鏈 + event 型別）
- 動態選擇證據：含評估意圖的語音任務實際觸發 F7；不含評估意圖的（zh_command）實際**未**呼叫 F7——選擇非固定流水線。
- README §4 含 ReAct 流程圖與使用方式。
- **缺口：無**（已誠實披露 rule-based 限制）。

### A3. 基礎 — 取得照片並完成影像處理任務（10 分）

- **判定：PASS**
- 真實照片：Wikimedia Commons 南京東路一段 panoramio (2)+(3)，作者 Tianmu peter，**CC BY 3.0**，4000×2248，未裁切未修改（SHA-256 與 upstream 一致）。
- Provenance（URL/授權/作者/SHA/同場景驗證/被棄候選）：`phase7_6_supplement/images/real/provenance.json`。
- Stitching 結果：Panorama **4000×2378** 可解碼；F7 `quality_pass=True`，coverage **0.9602**，inlier_ratio **0.6121**，good matches **116**，inliers **71**，4/4 gates——與原始報告（`phase7_6_supplement/outputs/real_image_c.json`）一致。
- README §6–8 展示 input A/B、panorama、F7 結果（相對路徑）。
- **缺口：無**。

### A4. 進階 — Cache 前後比較（10 分）

- **判定：PASS**
- 實作：`src/cache/`（內容 SHA-256 key、metadata.json+arrays.npz、無 pickle、bypass 副作用工具、原子寫入、stale 驗證層 Phase 7.4）。
- **實測實驗**（`outputs/benchmark/`，Phase 5 官方 benchmark）：相同輸入照片、相同任務、wall-clock、無 mock、每模式 warmup=1 + n=5：
  - no_cache 0.3588 s（mean）vs warm_cache **0.2827 s** → **1.269× speedup / 21.22% time reduction**
  - hit rate 0.3977（35 hits / 53 misses）、read errors 0
  - **正確性：三模式輸出完全一致**（keypoints/matches/inliers/panorama 尺寸/quality_pass/panorama 檔案 SHA-256）
- 證據：`screenshots/cache/benchmark_summary.md`、`screenshots/cache/benchmark_cache_events_sample.json`（原始：`outputs/benchmark/benchmark_results.json`）。
- 誠實披露：F6 cache key 含 save_path → 重複 Agent 執行常 miss（不偽造 hit）；未宣稱並行。
- **缺口：無**。

### A5. 進階 — STT + TTS（10 分）

- **判定：PASS**
- 以 Phase 7.6 Human Voice E2E 正式驗收（`phase7_6_supplement/docs/phase7_6_human_voice_report.md`）為準：
  - **STT（Whisper small）真人 3/3** 成功（原始文字逐字記錄、未修正）
  - **TTS（eSpeak-NG）3/3** 成功（WAV 可解碼）
  - **Human Voice 完整 F1–F7：2/3**（en_command、zh_natural）；zh_command 為 F1–F6（PARTIAL：Whisper 簡體「评估」未命中凍結繁體 EVAL_WORDS，未以人工方式補足）
- 語音閉環流程圖於 README §13；分列統計（STT 3/3 / TTS 3/3 / full F1–F7 2/3 / F1–F6 3/3）分開列出不混合。
- 證據：`screenshots/voice/whisper_stt_results.json`、`human_voice_e2e_results.json`、3 個 eSpeak 回覆 WAV、ReAct JSONL。
- **缺口：無**（限制已於 README §19 誠實列出）。

## B. README

- **完成：** `README.md`（21 節全數：Overview / Motivation / Architecture / ReAct Workflow / 8 Functions / Image Acquisition / Stitching Pipeline / F7 / Cache Design / Cache Performance / STT / TTS / Human Voice E2E / Installation / Environment / How to Run / Project Structure / Experimental Results / Limitations / Future Work / Rubric Checklist）
- 舊 README 已備份：`README.md.before_final_20261126_155519`（未覆蓋）。
- **圖片/證據引用：15 項**（3 PNG 視覺化、1 SVG 架構圖、2 輸入照片、1 panorama、6 JSON/JSONL、2 WAV、2 MD）；相對路徑**全部實測存在**（25 個連結檢查通過，唯一例外為本報告檔本身，已一併提交）。
- 架構圖標示「Architecture Diagram（自繪示意圖，非執行截圖）」；其餘皆為實際執行產出或原始證據。
- 所有數字與原始報告一致（已逐項對照：673/1、71/71、4000×2378、0.9602、0.6121、1.269×、3/3、2/3）。
- 無 Token/密碼/私人資訊（已掃描）。
- 未完成標記：無（所有項目均有證據）。

## C. Core Integrity

- **Frozen files SHA-256：71/71 PASS**（`backup_phase76/phase76_baseline.sha256`，README 提交前複驗）。
- **Regression：673 passed, 1 skipped, 0 failed**（README/證據新增後再執行確認，文件未影響測試）。
- **核心程式修改：0**（未修改 src/ 任何既有檔案、tests/、requirements.txt）。
- **原始檔案全數保留：** 3 個真人 MOV（SHA 前後一致）、轉換 WAV、原始照片、panorama、JSONL、舊報告（`docs/`、`phase7_6_supplement/docs/`）皆未刪除未覆蓋。
- Git：0 個 tracked 修改；未 commit 前工作區僅新增檔案。

## D. GitHub

- **Repository:** `https://github.com/YCSU-Emily/MMIP.git`（既有 remote origin，未新建、未猜測 URL）
- **Branch:** `main`（既有分支；遠端最新 commit 4058b04，本地與遠端同步後提交，未 force push）
- **Commit message:** `Add Week 11 Assignment 2 Multimodal AI Agent (EriXNet)`
- **Commit hash:** 見 push 後的 `git log -1 --oneline`（此報告為該 commit 的一部分，hash 無法預知；push 成功後回報於對話記錄）
- **Push 狀態：** ⚠️ **待推送（本環境無 GitHub 憑證）**。已安全合併遠端新 commit `e8a1bc2`（僅改 A1 README，與 A2 零重疊）；本地 `main` 已就緒（ahead 2）。本環境無 credential helper / token / SSH key / gh CLI，HTTPS push 回報 `could not read Username`——依規範未強推、未猜測。使用者在已認證環境執行 `git push origin main` 即完成；或提供 token 後由本機推送。
- **工作目錄：** A2 目錄內除既有 untracked 雜項（已 .gitignore 排除）外乾淨；**其他周（week10/week4/Week7）的使用者修改與 untracked 檔案未觸碰、未 stage**（來源非本次作業，依規範不 reset/checkout/clean/stash）。

## E. Final Verdict

**READY TO SUBMIT**（內容與證據全部就緒；剩餘步驟僅為在已認證環境執行 `git push origin main`）

理由：5 項評分標準全部有實際執行證據與 README 對應章節；core 完整性 71/71 + 673/1 通過；證據鏈（MOV→WAV→STT→Agent JSONL→panorama→F7→TTS WAV）可逐檔驗證；所有已知限制（rule-based planner、簡繁 EVAL_WORDS、eSpeak formant 品質、F6 cache key）皆誠實披露，未以文件美化取代實作。

**已停止：** 未開始 Phase 8 性質的擴充開發、未修改 frozen core、未製作 GUI。
