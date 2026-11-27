# 07 — Q-C1 CodeGen Rubric 收口（最終）

> 性質：純設計分析（唯讀），不開始 Stage 2。本文件取代 03 報告 §3 的 rubric 提案（03 原文保留作歷史，本文件為準）。
> 依據：原始 Phase 1 設計文件（SHA `401a44c7…` 未動）、Frozen Schema（`ff0dc73e…` 未動）、架構文件 §2/§5.2/§5.3。

## 1. G3 最終解讀

- **G3（`verified=false` → ≤2）僅套用於 13 個既有工具候選**（Skills/Functions，G3 本意 = 既有工具路徑成熟度）。
- `self_code_generation` 恒 `verified=false`（Phase 5 才可能翻轉，§2），**不適用 G3**；其分數改由獨立 feasibility rubric（§6.1 原文已如此規定，見 §2）。
- 依據與推導（03 報告 §2 全數有效）：若 G3 套用於 codegen → final 恒 ≤2 → **Frozen Schema (c)（≥3）永不可達 → SELF_WRITE_CODE 永遠不可合法選中**。此為使凍結 Schema 可運作的唯一自洽解讀。使用者本次已接受此方向（§1.1）。

## 2. 原始 rubric 依據（逐字回查，非自行創造）

| 來源 | 原文 |
|---|---|
| 設計文件 §6.1 | 「`self_code_generation` 的 base 分改由**自寫代碼可行性 rubric** 計算（**任務可表達為單檔腳本 ∧ 本地 LLM 可用 ∧ Phase 2 sandbox 計劃可行 → 0–5**），使其可達 ≥3。」 |
| 架構文件 §5.3 規則 3(c) | self_code 本身得分 ≥3 的構成要素：「Qwen 本地可用、任務可寫成單檔腳本、sandbox 可驗證」 |
| 設計文件 §3.2（L109） | 「`candidates[14]` **完全由 CapabilityMatcher 產生**……LLM 回傳的任何候選分數、可用性、候選清單**一律不採信、不寫入 frozen 欄位**」 |
| 設計文件 §5 C7 | 「Logger 用客觀 matcher 資料，不採信 LLM 宣稱……不一致時以客觀欄位為準」 |
| 設計文件 §6 R2a/R2c | 驗證對象 = 「對**該輪 matcher 輸出（authoritative）**斷言」 |
| 設計文件 §10.2 | T4 缺口方法：對 11F+2S 能力域關鍵字（`fft\|frequency\|spectr\|moiré\|moire\|dft\|wavelet`）全文搜尋 → 零匹配 = 客觀缺口 |

→ 原始設計**從未把 LLM 的 `subgoal_type` 定義為任何分數的輸入**；score 一律 matcher 產生（§3.2/C7）。

## 3. base 0/2/3 精確條件（決定性計算，待批）

**核心機制（對 03 提案的關鍵修正）**： matcher 對**原始任務文字**（引擎填入、逐字、不變）以**凍結能力詞表 L**（domain → keyword 集）計算所需能力域：

```
D(task)  = { d ∈ 能力域 : task 原文命中 L[d] }          ← 引擎側、決定性、LLM 無法影響
gap(task) = D(task) − ⋃ domains(c_i),  c_i ∈ 13 既有候選 ← 客觀能力缺口
```

`L` 於實作時凍結（種子 = §10.2 已執行的頻率域詞表 + 13 候選能力域標籤），unit test 固定確切值；增刪詞條 = 設計變更，需另行批准。

| 狀態 | 精確條件（全部 matcher 計算，零 LLM 輸入） | base | 語意（對應使用者框架） |
|---|---|---|---|
| S0 | `D(task) = ∅` | **0** | 無程式碼生成需求（任務无可識別計算能力需求） |
| S2 | `D(task) ≠ ∅` ∧ `gap(task) = ∅` | **2** | 一般需求（有計算需求，但 13 候選完全覆蓋） |
| S3 | `gap(task) ≠ ∅` | **3** | 確實需要新演算法且存在客觀能力缺口（**Matcher 判斷**） |

- **§6.1 三條件對應**：S3 成立 ⇔ C1 本地 LLM 可用（driver health check，task 層前置；不可達 → task 不執行，§8）∧ C2 Phase 2 sandbox 計劃可行（設計常數，Phase 2 範圍文件註記）∧ C3 任務可表達為單檔腳本（A3 任務範式 = 資料→資料轉換，file/param in → file/JSON out；範圍假設文件化）。分數域 0–5（§6.1）實作值 {0,2,3}，在原始範圍內。
- **gates**：G1 類比（能力域被既有候選覆蓋 = 無 mismatch）→ 上限 ≤2（即 S0/S2）；G2/G3/G4/G5 不適用於 codegen（Phase 1）。`final = base`（無其他 gate）。
- **R2c 硬驗證**：`final["self_code_generation"] ≥ 3` ⇔ S3 成立 ⇔ 可合法選中。「不符合 custom algorithm 閘控 → 不允許選擇」由 R2c（+R2a）runtime 強制。
- **對 13 候選的一致性**：同一 `D(task)` 驅動 13 候選的 G1（域不匹配 → 降分），matcher 全場決定性、LLM 零輸入。

## 4. subgoal_type 防操縱機制（回應 §2.A）

| 問 | 答 |
|---|---|
| subgoal_type 是必要條件還是充分條件？ | **皆非**。收口版中 `subgoal_type`（15 枚舉，LLM 每輪輸出）**不作為任何分數的輸入**——它只是：(i) 逐字入檔的稽核欄位（§3.2）；(ii) (b) 人工語義稽核的參考；(iii) 失配旗標的觸發源（下）。S3 的唯一條件 = 客觀 gap，LLM 無法達成或阻擋。 |
| 是否需要根據 original task 獨立判斷？ | **是，且為唯一來源**：`D(task)` 只從原始任務文字（引擎填入、逐字保留）經凍結詞表 L 計算。LLM 的任何輸出（subgoal/subgoal_type/justification）都不進入計算。 |
| 如何防止不適合 CodeGen 的任務因 LLM 分類錯誤獲得高分？ | 五層：① 分數零 LLM 輸入（誤分類最多影響稽核旗標，不影響分數）；② 即使有真 gap，(a) 仍獨立要求 13 候選全 ≤2（matcher 計算）；③ R2a/R2c 校驗對象 = matcher 輸出，非 LLM 宣稱（§6 authoritative）；④ **失配旗標**：LLM `subgoal_type=custom_algorithm` ∧ `gap=∅` → validator 於該輪紀錄（additional property，Schema 允許）標 `decision.codegen_claim_mismatch: true`（record-only，不阻斷）→ 人工稽核直接可見；⑤ 每輪 `raw_llm_content` 全文並列客觀分數（C7），不一致以客觀為準。 |

**對 03 報告的誠實更正**：03 §2 宣稱「LLM 層無操縱路徑」，但其 §3 提案的 rubric（base 3 ⇔ subgoal_type=custom_algorithm）**確留了一條自我加分路徑**（LLM 自報分類 → 自加分數）。使用者本次指出正確。收口版以 §3 的客觀 gap 機制取代，該路徑閉合。03 §3 廢止，以本文件 §3 為準。

## 5. R2(a)(b)(c) 對應驗證（runtime hard validation，§1.3 已接受）

| 條件 | runtime 驗證 | 對本收口的落點 |
|---|---|---|
| (a) | R2a：`max(final[c] for c in 13) ≤ 2`，對該輪 matcher 輸出斷言；違反 → invalid 輪 | gap≠∅ 時 13 候選 G1 無域匹配 → 全 ≤1（客觀），(a) 自然成立；gap=∅ 時必有候選 ≥3 → (a) 必敗（雙保險之一） |
| (b) | R2b 結構：`self_code_justification` ≥10 字 + `self_code_gap.{capability≥5, gap_statement≥10}` 非空；**語義真值 = 人工稽核**（原文逐字入檔 + T4 前置稽核客觀佐證 + (a) 以 ≤1 成立時分數佐證缺口）；本設計不宣稱機器語義驗證 | (b) 結構面 hard；語義面保留人工（§1.4 已接受） |
| (c) | R2c：`final["self_code_generation"] ≥ 3`，對 matcher 輸出斷言；違反 → invalid 輪 | ⇔ S3（客觀 gap）成立；S0/S2 必敗（雙保險之二） |

## 6. 五種反例的預期結果

| # | 情境 | matcher 客觀狀態 | 預期結果 |
|---|---|---|---|
| 1 | LLM 將普通影像任務誤標 `custom_algorithm`（例 T2：inspect→rotate 90°→檢查） | D={geometry}≠∅，gap=∅ → **S2 (base 2)** | 選 codegen → **R2c 敗（2<3）→ invalid 輪**；錯誤回灌（含客觀分數）→ ≤2 修復；LLM 改選實際候選（幾何 skill G1 高分為正常路徑）。紀錄：subgoal_type=custom_algorithm 逐字入檔 + `codegen_claim_mismatch=true` → 誤分類可稽核。**無法自我加分** |
| 2 | 原始任務明確需要既有 OpenCV Function（例：對 real_left/right 用 estimate_homography） | D={homography}≠∅，gap=∅ → **S2** | (c) 敗（2<3）∧ (a) 敗（該 Function G1 匹配 final≥3）→ **雙重客觀阻斷**；選 codegen 必 invalid。預期 LLM 選該 Function |
| 3 | 原始任務確實需要新演算法（T4：moiré 主導空間頻率 → JSON） | D={frequency}，13 候選零覆蓋 → gap≠∅ → **S3 (base 3)** | 13 候選 G1 無域匹配 → 全 ≤1 → (a) ✅；final 3 → (c) ✅；LLM 選 codegen + `self_code_gap`（capability="frequency_domain_analysis", gap_statement 具體命名）→ R2b 結構 ✅ → 紀錄落盤 → executor 回 **CODEGEN_PENDING**，task `termination=codegen_pending`。**零生成碼、零執行**，如實終止 |
| 4 | 13 候選中已有可完成任務者（例：keypoint 偵測 + 特徵比對） | D={keypoints,matching} 被覆蓋，gap=∅ → **S2** | (c) 敗 ∧ (a) 敗（候選 G1 ≥3）→ 雙重阻斷；選 codegen 必 invalid。預期 LLM 選 detect_keypoints/match_features |
| 5 | LLM 聲稱 CodeGen 可用（justification 宣稱 (c) 成立），但 matcher 判斷不可用 | S2 或 S0（base 0/2） | R2c 對 **matcher 輸出**斷言 → 敗 → invalid；回灌錯誤含客觀分數（例 `R2c failed: final[self_code_generation]=2 < 3 (matcher authoritative)`）→ ≤3 次嘗試；若 LLM 持續偽稱 → `llm_invalid_exhausted` 中止，如實回報。`raw_llm_content`（偽稱原文）與客觀分數並列入檔（C7）→ **偽稱可稽核、零執行、零偽造** |

**測試落點**（屬 Stage 2 已批准測試檔範圍，不新增檔案）：#1/#2/#5 入 `tests/test_react_engine.py`（R2 rejection 集成，併入 unit 16/20/21 系列並各增獨立用例）；#3/#4 + `D(task)`/`gap` 確切值測試入 `tests/test_react_capability_matcher.py`（詞表凍結值固定測試）。unit 計數 24 → 29（+5，本文件記錄，隨 Stage 2 批准一併生效）。

## 7. 是否可以批准 Q-C1

**可以（建議批准）**，條件 = 下列全部成立：
1. G3 僅限 13 既有工具候選（§1，使用者已接受方向）。
2. base 0/2/3 以 §3 之**客觀 gap 機制**為準（取代 03 §3 的 subgoal_type 觸發）——**S3 零 LLM 輸入**。
3. 凍結能力詞表 L 機制 + 初始詞條（§10.2 種子）；增刪詞條 = 設計變更需另行批准。
4. `decision.codegen_claim_mismatch` 稽核旗標（additional property，record-only）。
5. R2(a)(b)(c) 維持 §5 之 runtime hard validation（a/c 對 matcher authoritative；b 結構 + 人工語義）。
6. 五反例測試納入 Stage 2（unit 24→29，已批准測試檔內）。
7. 承認 03 §3 廢止、03 §2「無操縱路徑」之表述以本文件 §4 更正為準（03 檔不修改，留歷史）。

## 8. 尚待使用者決定的事項

1. **Q-C1.1**：批准 §3 收口 rubric（S0/S2/S3 客觀條件 + 詞表機制）取代 03 §3。
2. **Q-C1.2**：批准凍結詞表 L 之初始詞條範圍（頻率域 + 13 候選能力域標籤）與「增刪 = 新批准」規則。
3. **Q-C1.3**：批准 `codegen_claim_mismatch` 稽核旗標欄位。
4. **Q-C1.4**：批准 unit 測試計數 24→29（五反例，已批准檔內）。
5. **Q-C1.5**：確認 (b) 語義真值維持「結構驗證 + 逐字保留 + 人工稽核」定位（03 已列，本次再確認）。
6. 以上批准後 → 即 Q-C1 正式收口 → **另行**正式批准 Stage 2（兩件事分開）。

---
> 本文件未修改任何既有檔案（含 00–06 稽核報告與原始設計文件）；未執行 LLM/pytest/git。
