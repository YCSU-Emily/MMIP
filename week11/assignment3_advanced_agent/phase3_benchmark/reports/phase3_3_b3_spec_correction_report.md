# Phase 3.3 — B3 (B-S3 Ground Truth) Specification Correction Report

| 項目 | 值 |
|---|---|
| 授權 | B3 — B-S3 Ground Truth Specification Correction（僅限修正 B-S3 GT；不含 Dataset Generation） |
| 依據 | `phase3_3_bs3_ground_truth_audit.md`（使用者已審查並批准） |
| 執行時間 | 2026-11-26（UTC+08:00） |
| 環境 | Python 3.11.17、cv2 5.0.0、numpy 2.x |
| 狀態 | **完成 — 所有驗證通過；等待人工審查後方可進入 Dataset Generation** |

---

## 1. Correction 原因

Pre-generation mathematical audit（`phase3_3_bs3_ground_truth_audit.md`）證明已批准的 B-S3 `A_gt_construction` 公式：

- 施作的是**正向旋轉**（`M_rot` 線性部未取逆）而非 spec relationship 要求的**逆向映射** `p_image1 = A_gt · p_image2`；
- 違反 spec 自身的 AC2（4-corner reprojection 123.510 px ≥ 10 px）與 AC3（implied angle −3.000000°，|Δ| = 6.000 ≥ 0.3°）；
- 即原公式下 B-S3 無可通過的解 —— spec 內部自相矛盾。

使用者審查稽核報告後批准 B3 修正。

## 2. BEFORE / AFTER 公式

**BEFORE**（錯誤，已移除）：

```
A_gt_2x3 = [[r00, r01, r02 + 1800], [r10, r11, r12 + 0]]
（其中 M_rot = [[r00,r01,r02],[r10,r11,r12]] 為 getRotationMatrix2D 輸出）
```

**AFTER**（`T(1800,0) @ M_rot⁻¹`，column-vector convention，`p_image1 = A_gt * p_image2`）：

```
A_gt = T(1800,0) @ M_rot^-1,  T = [[1,0,1800],[0,1,0],[0,0,1]]
canonical 2x3:
  A_gt_2x3 = [[r00, r10, -(r00*r02 + r10*r12) + 1800],
              [r01, r11, -(r01*r02 + r11*r12)]]
  A_gt_3x3 = [A_gt_2x3; (0,0,1)]
```

M_rot = `cv2.getRotationMatrix2D(center=(1100,1124), angle=+3.0, scale=1.0)` 維持不變（未重新猜測旋轉中心、未改變 +3° 定義、未改 translation/crop offset/影像尺寸、未改 AC2/AC3 門檻）。

## 3. 完整凍結矩陣（A_gt，float64，row-major 9 值）

```
[ 0.9986295347545738,  -0.052335956242943835,  1860.3331265870377,
   0.052335956242943835,   0.9986295347545738,   -56.0291489313793,
   0.0,                     0.0,                    1.0]
```

已寫入 `task_b_panorama.json` B-S3 `ground_truth.A_gt_frozen_9_values_row_major`（新 key，schema `additionalProperties` 非限制，驗證通過）。

## 4. 修改檔案與 SHA-256

| 檔案 | BEFORE | AFTER |
|---|---|---|
| `benchmark/task_b_panorama.json` | `4ce60d90d869e8243e1cae191cc68fcb92d958f1620250835c890348a738eb68` | `0d3bc23d7263295323c0cd6c6bcc012ba608c4c6f9a15d6f44bdb64692a7ebca` |
| `reports/phase3_3_dataset_plan.md` | `760250a5c44e4fc30d330d4f8a48b09cdac17663118af8f7841ac30a03260bf1` | `fa1a4bd199d7cf7aaf42774a3cea152637a3349d0fd1000bd19ef72e2e47daf7` |

**變更範圍（backup vs current 逐行 diff 驗證）：**
- `task_b_panorama.json`：恰好 3 行（`A_gt_construction` 1 行替換 + `A_gt_frozen_9_values_row_major` 1 行新增；含縮排共 2 加 1 減）。**其他任何 case/欄位未動。**
- `phase3_3_dataset_plan.md`：恰好 5 處（L5 status；§3 生成步驟公式行；§7 說明文字；§7 新增 B3 表行；§11 status）。

## 5. Backup 清單

| Backup | SHA-256 | 對應 BEFORE |
|---|---|---|
| `baseline/spec_edits_backup/task_b_panorama.json.b3.bak` | `4ce60d90d869e8243e1cae191cc68fcb92d958f1620250835c890348a738eb68` | 同 BEFORE ✓ |
| `baseline/spec_edits_backup/phase3_3_dataset_plan.md.b3.bak` | `760250a5c44e4fc30d330d4f8a48b09cdac17663118af8f7841ac30a03260bf1` | 同 BEFORE ✓ |

備份命名 `.b3.bak`，未覆寫任何既有備份（既有 `task_a_quality.json.pre_S3R3.bak`、`task_c_capability_gap.json.pre_S1.bak`、`phase3_3_dataset_plan.md.pre_all.bak` 未變動）。

## 6. 9 點數學驗證（Part 2，**全部重新計算**，非沿用 audit 舊值）

驗證腳本從**修正後的 JSON 讀取凍結 9 值**，再獨立重算 M_rot 與 canonical 公式：

- **凍結值 vs 獨立重算：max |Δ| = 0.0，BIT-EXACT match = True**
- M_rot 重算（fresh）：`[[0.9986295347545738, 0.052335956242943835, −57.31810304710008], [−0.052335956242943835, 0.9986295347545738, 59.10995480309723]]`

| 點（real_left 座標） | p_right_half | p_D（逐步法） | 凍結 A_gt·p_D（合成法） | err (px) |
|---|---|---|---|---|
| corner TL (1800, 0) | (0, 0) | (−57.318, 59.110) | (1800.000, 0.000) | 0.0e+00 |
| corner TR (3999, 0) | (2199, 0) | (2138.668, −55.977) | (3999.000, 0.000) | 0.0e+00 |
| corner BR (3999, 2247) | (2199, 2247) | (2256.267, 2187.944) | (3999.000, 2247.000) | 4.55e-13 |
| corner BL (1800, 2247) | (0, 2247) | (60.281, 2303.031) | (1800.000, 2247.000) | 4.55e-13 |
| rotation center (2900, 1124) | (1100, 1124) | (1100.000, 1124.000) | (2900.000, 1124.000) | 0.0e+00 |
| interior 1 (2500, 500) | (700, 500) | (667.891, 521.790) | (2500.000, 500.000) | 0.0e+00 |
| interior 2 (3200, 1500) | (1400, 1500) | (1419.267, 1483.784) | (3200.000, 1500.000) | 2.27e-13 |
| interior 3 (3900, 2100) | (2100, 2100) | (2149.709, 2046.326) | (3900.000, 2100.000) | 4.55e-13 |
| interior 4 (1900, 1200) | (100, 1200) | (105.348, 1252.232) | (1900.000, 1200.000) | 0.0e+00 |

**9 點 max 幾何 round-trip error = 4.547e-13 px。** Forward（逐步：crop → rotation）與 Inverse（凍結 A_gt 直接映射）一致性 = 同表 max 差異 4.547e-13 px。

## 7. AC2 / AC3 驗證

| 驗收 | 門檻 | 實測（凍結矩陣） | 判定 |
|---|---|---|---|
| AC2：4-corner reprojection（H 以 A_gt 代替，即「完美 pipeline」基線） | < 10 px | **4.547e-13 px** | PASS |
| AC3：\|implied angle − 3.0\|，implied = atan2(A[1,0], A[0,0]) | < 0.3° | angle = +3.0000000000°，\|Δ\| = 4.44e-16 | PASS |

## 8. 獨立交叉驗證

1. **A_gt × inv(A_gt) = I**：max 偏差 = **2.274e-13**。
2. **逐步幾何（Method A）vs 合成矩陣（Method B）**：9 點 max 差異 4.547e-13 px（無共用矩陣組合函式；Method A 以第一原理逐點計算）。
3. **OpenCV 實際 warpAffine 像素驗證**（與 spec 相同調用 `warpAffine(right_half_canvas, M_rot, (2200,2248), INTER_LINEAR, BORDER_CONSTANT, 0)`）：
   - 特徵點 real_left (3200, 1500) → right_half (1400, 1500)
   - 幾何預測 p_D = (1419.2672, 1483.7839)
   - 物理 warp peak = (1419, 1484)
   - 凍結 A_gt(peak) = (3199.72, 1500.20)；total err = (0.28, 0.20) px
4. **幾何誤差 vs raster interpolation error 分離**：
   - 幾何部分（float64、無影像）：max = **2.27e-13 px**
   - Raster/interpolation 部分（量測 − 幾何預測）：max = **0.27 px**（≤ 1 px，INTER_LINEAR 內插 + 整數像素離散）
   - 一致性：|total 0.28 − raster 0.27| = 0.011，幾何殘差 < 1e-9 ✓
5. **B-S2 / B-F3 回歸**：B3 編輯後 spec GT 未變（True/True），5 點 max reprojection = 0.0 px（各）。

## 9. Schema / duplicate-key 結果

| 檢查 | 結果 |
|---|---|
| JSON schema validation（3 個 task JSON vs `benchmark_schema.json`） | **PASS 3/3** |
| Duplicate-key validation（4 個 JSON，object_pairs_hook） | **PASS 4/4** |
| B-S3 GT 一致性（9 值存在、有限、公式含 canonical 2×3、舊公式已離去 JSON） | **PASS 4/4** |
| `benchmark_schema.json` 未修改（SHA `e36a401f…` 不變） | PASS |

## 10. Plan 與 JSON 一致性

| 檢查 | 結果 |
|---|---|
| Plan §3 含 canonical 2×3 公式 + `T(1800,0) @ M_rot^-1` 註記 | PASS |
| Plan 引用 `A_gt_frozen_9_values_row_major` | PASS |
| 舊公式殘留：僅 §7 B3 修正記錄行的**歷史引用**（與 S1 行引用舊 0.0087/0.0875 相同模式；§3 生成指令處已無舊公式） | PASS（範圍化檢查） |
| Register 17 entries / 15 outputs / 2 absent（`A.missing_photo`、`B.missing_right`）不變 | PASS |
| 24 個 case_id（task_a 10 + task_b 9 + task_c 5）不變 | PASS |
| 未修改任何其他 benchmark case（B-S2/B-F3 GT 逐值比對、task_a/task_c SHA 不變） | PASS |

## 11. Protection audit（Part 4，修正後複查）

| 檢查 | 結果 |
|---|---|
| Git HEAD = bd55b34 | PASS |
| 保護 manifest 115/115（A2 71 + A3 protected 43 + skills_agent 1） | PASS |
| 7 個 `workspace/input/` 素材 SHA 不變 | PASS |
| 原有 6 個 Git M 不變（week4×2、week10×4） | PASS |
| Phase 3.2 其餘 8 檔案存在且未修改；task_a/task_c/schema SHA 與 S1/S3/R3 後記錄一致 | PASS |
| `datasets/` = 3 個空目錄、0 檔案（保持原狀，未新增/刪除/寫入） | PASS |
| 無 `generate_datasets.py`；無任何 Dataset 檔案 | PASS |
| `git diff --check` clean | PASS |
| 未 commit、未 push（`git log -1` = bd55b34 不變） | PASS |

## 12. Git status

- HEAD = `bd55b34`（docs: record push credential blocker in submission report）；無新 commit、無 push。
- `phase3_benchmark/` untracked 檔案：20 個 = 16（S1/S3/R3 後）+ 1（B-S3 audit report）+ 2（新 `.b3.bak`）+ 1（本報告）。Part 4 計數 19 為本報告寫入前之值。
- 本階段對磁盘的寫入：2 個被授權檔案的修改 + 2 個新備份 + 本報告。無其他寫入。

## 13. 未解決問題

1. **無數學未決項**：B-S3 GT 已閉合（凍結 9 值 bit-exact 可重現；AC2/AC3 可通過；B-S2/B-F3 回歸通過）。
2. **流程未決項（等待使用者下一次明確批准）**：
   - Dataset Generation（`generate_datasets.py` + 15 個輸出 + calibration/env/manifest + assertions + 可重現性）仍未授權 —— 本次 B3 授權**不構成** Dataset Generation 授權。
   - 三個空 `datasets/` 目錄（`task_a/`、`task_b/`、`task_c/`）保持原狀；generator 交易式流程預定使用該路徑，若使用者要求刪除請另行指示。
3. **記錄事項**：plan §8 章節標題「B3 — Reproducibility test design」與本修正標籤「B3」重名（plan 原有用法）；plan 表格與本報告以「B3 (B-S3 GT)」區分。無功能影響。
