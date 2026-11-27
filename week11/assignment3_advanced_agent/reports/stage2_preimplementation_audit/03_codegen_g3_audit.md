# 03 — Audit C：SELF_WRITE_CODE 的 G3 關鍵問題（最高優先）

> 方法：逐字比對 `docs/phase1_architecture.md` §2/§5.2/§5.3（SHA `2efa39fac548fb34`）與
> `docs/decision_record_schema.json`（FROZEN，SHA `ff0dc73ec710a244`）。未修改 G3、R2 或任何檔案。

## 1. 規則原文

- **G3（架構文件 §5.2）**：「未驗證：`verified == false` 的候選 → ≤ 2，且不得作為 self_code 以外的唯一選擇時需註記」。
- **狀態規則（§2）**：「『已驗證可呼叫』必須在 Phase 2 以實際執行證據更新，在此之前決策紀錄中該候選的 `verified` 欄位為 `false`」；§2 表 #14：self_code_generation「待 Phase 5 實作後驗證」。
- **決策規則 3（§5.3）**：自我代碼觸發條件（必須同時成立並寫入紀錄）：(a) 全部 13 個既有候選 `final_score ≤ 2`；(b) 缺口能清楚命名（例：「需要頻率域 notch filter，無任何候選提供」）；(c) **self_code_generation 本身得分 ≥ 3（Qwen 本地可用、任務可寫成單檔腳本、sandbox 可驗證）**。
- **Frozen Schema**：`candidates[].id` 枚舉含 `self_code_generation`（14/14 必現）；`decision.self_code_justification.description` 逐字重述 (a)(b)(c)。

## 2. 矛盾推導（逐項回答）

**Q：G3 是否應只限制既有 13 個工具候選？**
若 G3 按字面套用於全部 14 候選：Phase 1 中 `self_code_generation` 恒 `verified=false`（§2：Phase 5 才可能翻轉）→ G3 恆生效 → codegen `final ≤ 2` 恆成立 → **R2(c)（final ≥ 3）邏輯上永不可達成** → SELF_WRITE_CODE 永遠無法被合法選中 → Frozen Schema 的枚舉項、`self_code_justification` 規範文字、以及老師要求「每次決策從 2 Skill + 11 Function + 自行撰寫中抉擇」在 Phase 1 全部不可實現。
**結論：G3 必須只限制既有 13 個工具候選**，否則本階段目標不成立。

**Q：SELF_WRITE_CODE 是否應使用獨立 feasibility rubric？**
是，且**架構文件本身已提供依據**：§5.3 規則 3(c) 明言 codegen 得分的構成要素是「Qwen 本地可用、任務可寫成單檔腳本、sandbox 可驗證」——這是**獨立於 `verified` 旗標的評分基準**，文件並未要求 codegen 的 base 分來自 verified 狀態。G3 的立場（§5.3 規則 2：「成熟路徑優先，self_code 是逃逸路徑不是預設」）也是把 self_code 與 13 條工具路徑**分類對待**。

**Q：此解讀是否與原始設計文件及 Frozen Schema 一致？**
一致（四項依據）：(i) Frozen Schema (c) 必須可達成（凍結規範文字）；(ii) §5.3(3)(c) 的獨立評分要素原文；(iii) G3 條文末尾「不得作為 **self_code 以外**的唯一選擇時需註記」已把 self_code 從 G3 語境中區分；(iv) 自洽性——唯一使 (a)(b)(c) 三條件同時可運作的解讀。

**Q：是否有其他可能解讀？**
- (a) codegen 視為 verified=true：不可行——`mark_verified` 只接受**真實執行證據**，Phase 1 禁止生成/執行生成碼 → 將是偽造證據（違禁）。
- (b) 放寬/移除 R2(c)：違禁（本任務明文「不得自行修改 G3 或 R2」；且 Schema description 為規範文字）。
- (c) 不驗證 (a)(b)(c) 即可選 codegen：違反 Frozen Schema description。
- (d) codegen 留待 Phase 2 才進入決策空間：違反老師要求與 T4 驗收（Phase 1 起 14 候選必含 codegen 且 LLM 可真正選擇）。
**無其他可行解讀。**

**Q：若不採用此解讀，R2(c) 是否永遠無法成立？**
是（見上推導）。採用後 R2(c) 在 T4 類任務（custom_algorithm + 真實能力缺口）可達成。

**Q：是否可能造成 Agent 為選 CodeGen 而操縱其他候選分數？**
**LLM 層：無操縱路徑。** 所有分數由 matcher（決定性規則引擎）計算；R2(a)/(c) 校驗對象是 **matcher 輸出**，不是 LLM 陳述；LLM 對候選的任何自述只進 `candidate_considerations`/`raw_llm_content`，不影響分數，更不影響 R2 判定。
**設計層（rubric 本身被調參）：有殘留風險，以三重防線緩解**：
1. rubric 為純函數 + **unit test 固定確切分數**（改 rubric 必伴隨新測試與審查）；
2. 即使 codegen 分數調高，(a) 仍獨立要求 13 候選全 ≤2（objective）——雙條件同時成立才合法；
3. codegen base 受 subgoal_type 閘控（見下 rubric）：非 custom_algorithm 子目標 base≤2 → (c) 直接不成立；子目標分類本身每輪記入紀錄（可稽核）。
**T4 無操縱**：其 13 候選 ≤1 完全來自客觀能力域映射（頻率域能力缺口已由唯讀 grep 稽核證實：11F+2S 零匹配，設計文件 §10.2）。

## 3. 提議的 codegen feasibility rubric（決定性、待批准 Q-C1）

```
base(self_code_generation) =
  0，若 driver 起點 LLM health check 失敗（紀錄在案）
  2，若 subgoal_type != custom_algorithm
  3，若 subgoal_type == custom_algorithm
gates：G1 可適用——若子目標能力域完全被既有候選覆蓋 → ≤1（無需自寫）
       G2/G3/G4/G5 不適用於 codegen（Phase 1）
final = base − gate 降分
```
- T4 路徑驗證：subgoal_type=custom_algorithm → base 3；頻率域缺口 → G1 不降 → final 3 → (c) ✅；13 候選 G1 → ≤1 → (a) ✅。
- 普通影像任務：subgoal_type ∈ {image_quality, geometry_transform, ...} → base 2 → (c) ❌ → codegen 不可合法選中（逃逸閘門）。
- 「sandbox 可驗證」要素：Phase 1 以常數 `true`（Phase 2 範圍，文件註記）；「Qwen 本地可用」由 health check 覆蓋。

## 4. 判定與待批事項

**判定：PASS（分析完成，唯一可行解讀已確定，無操縱路徑）**
**待使用者批准（Q-C1）**：
1. G3 僅適用於 13 個既有工具候選（§2 推導）。
2. 採用 §3 之 codegen feasibility rubric（base 0/2/3 三級 + G1 可降 + subgoal_type 閘控）。
3. 確認 (b) 維持「結構驗證 + 逐字保留 + 人工稽核」定位（語義真值非機器驗證項，不宣稱已驗證）。
