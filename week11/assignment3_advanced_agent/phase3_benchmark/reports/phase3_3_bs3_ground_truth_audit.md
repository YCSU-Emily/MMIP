# Phase 3.3 — B-S3 Ground Truth 數學稽核報告（Pre-Generation Mathematical Audit）

| 項目 | 值 |
|---|---|
| 授權範圍 | Pre-Generation Mathematical Audit Only（唯讀數學稽核；不修改規格、不建立 generator、不生成 Dataset） |
| 執行時間 | 2026-11-26（UTC+08:00） |
| 環境 | Python 3.11.17（`erixnet_pytest_venv`）、cv2 5.0.0、numpy 2.x |
| 工作目錄 | `week11/assignment3_advanced_agent/phase3_benchmark/` |
| 狀態 | **完成 — 發現 B-S3 已批准合成公式數學錯誤；等待使用者審查並決定是否授權新 Specification Correction** |

---

## 0. Executive Summary

**結論：已批准的 B-S3 `A_gt_construction` 公式在數學上是錯誤的，會違反 spec 自身的 AC2 與 AC3 驗收門檻。**

- 已批准公式（`task_b_panorama.json` B-S3，逐字引用見 §2）：
  `A_gt_2x3 = [[r00, r01, r02 + 1800], [r10, r11, r12 + 0]]`（即「forward M_rot 加 x-offset」）
- 數學上正確的合成（符合 spec 自身定義的 `p_image1 = A_gt * p_image2`）：
  `A_gt = T(1800, 0) @ M_rot⁻¹`（逆旋轉 + 平移，column-vector convention）
- 數值證據：
  - 原公式：4-corner reprojection error = **123.510 px**（≥ 10 → AC2 FAIL）；implied angle = **−3.000000°**（|Δ| = 6.000 ≥ 0.3 → AC3 FAIL）。
  - 修正公式：4-corner reprojection error = **1.42e-14 px**（PASS）；implied angle = **+3.000000°**（PASS）；9 點 max error = 4.55e-13 px。
  - 兩種獨立方法（逐步幾何 vs 合成矩陣）一致至 1e-13 px；額外物理像素 warp 交叉驗證一致至 ≤1 px（INTER_LINEAR 內插誤差）。
- **B-S2、B-F3 已重新驗證：正確**（0.0 px，5 點 / 6 點）。
- 建議：新增 Specification Correction（以下稱 **B3**），僅修改 2 處文字（`task_b_panorama.json` B-S3 `A_gt_construction`；`phase3_3_dataset_plan.md` §3 行 161），**不改變任何驗收門檻**。等待使用者批准。
- 本次稽核：未修改任何規格、未建立 generator、未生成任何 Dataset、未 commit/push（見 §1、§11）。

---

## 1. Part 1 — 保護檢查（唯讀）結果

| # | 檢查 | 結果 |
|---|---|---|
| 1.1 | Git HEAD | **PASS** `bd55b34` |
| 1.2 | 保護 manifest（A2 71 + A3 protected 43 + skills_agent 1） | **PASS** 115/115 |
| 1.3 | 5 份 spec 檔 SHA 與上一階段記錄一致（task_a `2bd71b4c…`、task_c `3832b0ce…`、plan `760250a5…`、task_b `4ce60d90…`、schema `e36a401f…`） | **PASS** 5/5 |
| 1.4 | 7 個 `workspace/input/` 素材 SHA（前 16 hex 與 spec 記錄一致） | **PASS** 7/7 |
| 1.5 | 原有 6 個 Git M 檔案未變 | **PASS**（6 個，皆 week4/week10） |
| 1.6 | 未建立 `generate_datasets.py` | **PASS** |
| 1.7 | 未生成任何 Dataset 檔案 | **PASS**（0 個檔案；見下方附註） |
| 1.8 | `git diff --check` clean；`phase3_benchmark/` untracked 仍為 16 個檔案（11 p3.2 + plan + 3 backups + correction report） | **PASS** |
| 1.9 | 未 commit、未 push | **PASS** |

**附註（唯一異常，僅記錄、未處理）：** `phase3_benchmark/datasets/` 存在三個**空目錄**（`task_a/`、`task_b/`、`task_c/`，各 0 個檔案，建立時間 2026-11-26 17:36，推定為先前 Phase 3.2 規劃期間建立的空骨架）。空目錄對 git 不可見、不含任何資料、不影響任何 SHA 檢查。本次稽核依唯讀原則未刪除、未寫入。建議由使用者決定是否保留（generator 交易式流程本就會使用該路徑作為 staging/正式輸出位置）。

---

## 2. Part 2 — 原始規格引用（verbatim）

### 2.1 `benchmark/task_b_panorama.json` — B-S3（節錄）

```json
"generation_spec": {
  "base": "right_half.jpg (crop columns 1800..3999 of real_left, 2200x2248, JPG q95)",
  "op": "cv2.warpAffine(right_half, M_rot, dsize=(2200,2248), flags=INTER_LINEAR, borderMode=BORDER_CONSTANT, borderValue=(0,0,0)); expand=FALSE (same canvas, corners clipped — recorded)",
  "M_rot_construction": "cv2.getRotationMatrix2D(center=(1100, 1124), angle=+3.0, scale=1.0)",
  "rotation_center": [1100, 1124],
  "angle_deg": 3.0,
  "expand": false,
  "ground_truth": {
    "relationship": "p_image1 = A_gt * p_image2 (3x3, homogeneous)",
    "A_gt_construction": "A_gt_2x3 = [[r00, r01, r02 + 1800], [r10, r11, r12 + 0]] where M_rot = [[r00,r01,r02],[r10,r11,r12]] is the exact getRotationMatrix2D output; A_gt_3x3 = [A_gt_2x3; (0,0,1)]",
    "recorded_in": "datasets/task_b/manifest.json stores the EXACT computed M_rot (all 6 values) and A_gt (all 9 values), so verification never relies on reconstructing the rotation by hand"
  }
}
```

B-S3 驗收門檻（verbatim）：AC2 `max over 4 corners c of image2 of ||H*c - A_gt*c||_2 < 10 px, A_gt = exact matrix from datasets/task_b/manifest.json`；AC3 `abs(arctan2(H[1,0], H[0,0]) in deg - 3.0) < 0.3`。

**要點：** spec 未在任何地方硬編碼 A_gt 的 9 個數值 —— 數值由 `A_gt_construction` 公式定義，並由 `recorded_in` 聲明「以 manifest 中實際計算出的 9 值為準」。因此公式文字是唯一錯誤源；驗收門檻本身自洽。

### 2.2 `task_b_panorama.json` — B-S2 GT（verbatim）

```
"relationship": "p_image1 = A_gt * p_image2 (3x3, homogeneous)",
"A_gt_3x3": [[1, 0, 1740], [0, 1, 30], [0, 0, 1]],
"derivation": "p_left = p_right + (1800, 0); warp adds (60, -30); composed: p_left = p_right' + (1740, 30)"
```

### 2.3 `task_b_panorama.json` — B-F3 GT（verbatim）

```
"op": "crop right_half[:, 300:] -> 1900x2248 (covers real_left columns 2100..3999; overlap with left_half = real_left columns 2100..2199 = 100 px)",
"A_gt_3x3": [[1, 0, 2100], [0, 1, 0], [0, 0, 1]]
```

### 2.4 `reports/phase3_3_dataset_plan.md` — 相關行（verbatim）

- §2.2 資產表（行 107）：`B.right_rot3 | [B-S3] | right_rot3.jpg 2200×2248 JPG q95 | M_rot = getRotationMatrix2D(center=(1100,1124), angle=+3.0, scale=1.0); warpAffine(right_half, M_rot, (2200,2248), INTER_LINEAR, BORDER_CONSTANT, (0,0,0)), expand=false (corner clipping recorded) | exact M_rot (6 values) + composed A_gt (9 values) frozen in manifest; corner err < 10 px; angle cross-check < 0.3°`
- §3 生成步驟（行 157–161）：

```
right_rot3   : M_rot = cv2.getRotationMatrix2D((1100,1124), 3.0, 1.0)
               out = cv2.warpAffine(right_half, M_rot, (2200,2248), INTER_LINEAR,
               borderMode=BORDER_CONSTANT, borderValue=(0,0,0))   # expand=false, same canvas
               r = M_rot.ravel()  # [r00,r01,r02,r10,r11,r12]  -> FROZEN in manifest
               A_gt_2x3 = [[r00,r01,r02+1800],[r10,r11,r12+0.0]]; A_gt = [[…],[…],[0,0,1]]  # FROZEN
```

- GT convention（行 193–195）：`p_image1 = A_gt · p_image2`（homogeneous 3×3；maps image2 into image1's frame — the stitching direction）。

### 2.5 Skill 2 rotation API（`skills/image_geometry_transform/scripts/geometry_transform.py` 行 115–139，節錄）

```python
def op_rotate(img, args):
    ...
    c = np.cos(np.deg2rad(angle))
    s = np.sin(np.deg2rad(angle))
    ...
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    if expand:
        m[0, 2] += (new_w - w) / 2.0
        m[1, 2] += (new_h - h) / 2.0
    return cv2.warpAffine(img, m, (new_w, new_h), borderMode=cv2.BORDER_CONSTANT)
```

說明：B-S3 的生成 spec **不經由 Skill 2 API**，而是直接規定 `cv2.getRotationMatrix2D` + `cv2.warpAffine`（center 為 (1100,1124) 而非 Skill 的預設畫面中心；expand=false；border (0,0,0)）。語義與 Skill 2 rotate（expand=False 分支）一致，旋轉方向、warp 取樣方式相同，本稽核以 spec 直接規定的 cv2 調用為準。

---

## 3. Part 3 — 座標系定義與完整矩陣推導

### 3.1 座標系

- **所有座標皆為 OpenCV 影像座標**：原點在左上角，x 向右、**y 向下**，單位為像素。點寫成 column vector `[x, y, 1]ᵀ`；矩陣乘法為標準 `A @ B`（後發生的變換乘在左側）。
- **R**（real_left）：4000×2248，`workspace/input/real_left.jpg`。
- **L**（left_half = image1）：`R[:, 0:2200]`，2200×2248。L 座標與 R 座標相同：`p_L = p_R`（x ∈ [0, 2199]）。
- **H**（right_half，中間產物）：`R[:, 1800:4000]`，2200×2248。映射：`p_R = p_H + (1800, 0)`。
- **D**（right_rot3 = image2）：`warpAffine(H, M_rot, (2200,2248), INTER_LINEAR, BORDER_CONSTANT, (0,0,0))`，expand=false。點映射（forward point correspondence）：`p_D = M_rot · [p_H; 1]`。warpAffine 內部以 inverse sampling 取樣，但「源點 p_H 出現在 dst 的 p_D」的對應關係為上式。

### 3.2 每一步 transformation 的執行順序

1. **Crop**：`p_H = p_R − (1800, 0)`（H 座標，x ∈ [0, 2199]）
2. **Rotation**：`p_D = M_rot · [p_H; 1]`（M_rot 見 §3.3；旋轉中心 (1100, 1124) 在 H 座標，+3.0°，scale 1.0）
3. **（無 crop）**：expand=false，canvas 不變 2200×2248，旋轉後的角部被裁掉（已在 spec 記錄）。

### 3.3 旋轉矩陣（完整數值）

`cv2.getRotationMatrix2D(center=(1100, 1124), angle=+3.0, scale=1.0)` 的輸出（float64）：

```
M_rot = [[ 0.9986295347545738,   0.0523359562429438, −57.3181030471000810],
         [−0.0523359562429438,   0.9986295347545738,  59.1099548030972315]]
```

獨立再驗證：以第一原理重算 `α = cos(3°) = 0.9986295347545738`、`β = sin(3°) = 0.0523359562429438`、`r02 = (1−α)·cx − β·cy = −57.3181030471000810`、`r12 = β·cx + (1−α)·cy = 59.1099548030972315` —— **與 cv2 輸出 max |Δ| = 0.0**（完全一致）。

### 3.4 逐步座標（示例點 p_R = (2500, 500)）

| 步驟 | 座標 |
|---|---|
| 原始影像（R，real_left） | (2500.0, 500.0) |
| Crop 後（H，right_half） | (700.0, 500.0) |
| Rotation 後（D，right_rot3） | (667.891, 521.790) |
| 最終 A_gt 直接映射回 image1 座標（L/R） | (2500.000, 500.000)（誤差 4.5e-13 px） |

### 3.5 A_gt 推導

要求：`p_L = A_gt · [p_D; 1]`（spec 的 relationship；p_L 與 p_R 同座標系）。

```
p_D = M_rot · p_H            （§3.2 步驟 2）
p_H = M_rot⁻¹ · p_D
p_L = p_R = p_H + (1800, 0)  = M_rot⁻¹ · p_D + (1800, 0)
```

Homogeneous 合成（T 為平移矩陣）：

```
T      = [[1, 0, 1800],
          [0, 1,   0],
          [0, 0,   1]]

A_gt   = T @ M_rot⁻¹
```

2×3 仿射逆矩陣的標準式（M_rot = [[r00, r01, r02],[r10, r11, r12]]，正交部分之逆 = 轉置）：

```
M_rot⁻¹(2×3) = [[ r00,  r10, −(r00·r02 + r10·r12)],
                [ r01,  r11, −(r01·r02 + r11·r12)]]
```

代入後（**canonical 公式**，避免 3×3 逆的 1 ulp 路徑差異）：

```
A_gt_2x3 = [[ r00,  r10, −(r00·r02 + r10·r12) + 1800],
            [ r01,  r11, −(r01·r02 + r11·r12)]]
A_gt_3x3 = [A_gt_2x3; (0, 0, 1)]
```

**正確 A_gt 的 9 值（float64 全精度，建議凍結值）：**

```
A_gt = [[ 0.9986295347545738,   −0.052335956242943835,  1860.3331265870377],
        [ 0.052335956242943835,   0.9986295347545738,   −56.0291489313793],
        [ 0.0,                    0.0,                     1.0]]
```

### 3.6 已批准公式（原 A_spec）

```
A_spec = [[ r00,  r01, r02 + 1800],
          [ r10,  r11, r12],
          [ 0,    0,    1]]
       = [[ 0.9986295347545738,   0.0523359562429438,  1742.6818969528999],
          [−0.0523359562429438,   0.9986295347545738,   59.1099548030972],
          [ 0,    0,   1]]
```

**錯誤來源分析：** A_spec 的線性部是 `M_rot` 的線性部（未取逆），等於把「正向旋轉」再施作一次，且平移項只加了 crop offset、未做逆旋轉的平移補償。它不滿足 spec 自身定義的 `p_image1 = A_gt · p_image2`：實際上是 image1→image2 方向的近似（且方向亦錯），無法把 image2 座標映射回 image1 座標。

---

## 4. Part 4 — 數值驗證（9 點，含四角、中心、內部點）

方法 A（逐步幾何）與方法 B（合成矩陣）逐點比較；`A_gt` = §3.5 修正公式，`A_spec` = §3.6 原公式。參考真值 = 原始 R 座標（= L 座標）。

| 點 | p_R (image1 真值) | p_H (crop 後) | p_D = p_image2 (逐步) | A_gt·p_D (合成) | A_spec·p_D (合成) | A_gt pixel err | A_spec pixel err |
|---|---|---|---|---|---|---|---|
| H corner TL | (1800, 0) | (0, 0) | (−57.318, 59.110) | (1800.000, 0.000) | (1688.536, 121.139) | 0.0e+00 | 123.510 |
| H corner TR | (3999, 0) | (2199, 0) | (2138.668, −55.977) | (3999.000, 0.000) | (3875.490, −108.719) | 0.0e+00 | 123.510 |
| H corner BR | (3999, 2247) | (2199, 2247) | (2256.267, 2187.944) | (3999.000, 2247.000) | (4110.365, 2125.971) | 0.0e+00 | 123.510 |
| H corner BL | (1800, 2247) | (0, 2247) | (60.281, 2303.031) | (1800.000, 2247.000) | (1923.411, 2355.829) | 0.0e+00 | 123.510 |
| 旋轉中心 | (2900, 1124) | (1100, 1124) | (1100.000, 1124.000) | (2900.000, 1124.000) | (2900.000, 1124.000) | 0.0e+00 | 0.000 |
| interior 1 | (2500, 500) | (700, 500) | (667.891, 521.790) | (2500.000, 500.000) | (2436.965, 545.230) | 0.0e+00 | 66.045 |
| interior 2 | (3200, 1500) | (1400, 1500) | (1419.267, 1483.784) | (3200.000, 1500.000) | (3237.659, 1466.582) | 0.0e+00 | 45.141 |
| interior 3 | (3900, 2100) | (2100, 2100) | (2149.709, 2046.326) | (3900.000, 2100.000) | (3996.542, 1990.125) | 0.0e+00 | 112.420 |
| interior 4 | (1900, 1200) | (100, 1200) | (105.348, 1252.232) | (1900.000, 1200.000) | (1913.422, 1304.112) | 0.0e+00 | 107.254 |

- **A_gt（修正公式）：9 點 max |A_gt·p_D − p_R| = 4.547e-13 px**（float64 位元組級一致）
- **A_spec（原公式）：9 點 max = 123.510 px**
- 旋轉中心兩公式皆正確（任何繞該中心的旋轉/反旋轉都固定該點）—— 錯誤在非中心區域顯現。

### 4.1 4-corner reprojection（spec AC2 門檻 < 10 px）

| 矩陣 | max 4-corner error | implied angle = atan2(A[1,0], A[0,0]) | AC2 | AC3 (|Δ| < 0.3°) |
|---|---|---|---|---|
| A_gt（修正） | **1.421e-14 px** | **+3.000000°**（Δ = 0.0000） | PASS | PASS |
| A_spec（原公式） | **123.510 px** | **−3.000000°**（Δ = 6.0000） | FAIL | FAIL |

### 4.2 正/逆向一致性

- `A_gt @ inv(A_gt)` = I，max 偏差 = **2.274e-13**（3×3 路徑）。
- Forward（逐步：crop → rotate）與 Inverse（A_gt 直接映射）對全部 9 點 round-trip 一致至 4.5e-13 px。
- B-S2 重驗證：A_gt [[1,0,1740],[0,1,30]]，5 點（含四角 + 中心）max error = **0.0 px** → 正確。
- B-F3 重驗證：A_gt [[1,0,2100],[0,1,0]]，6 點（含四角 + 2 內部）max error = **0.0 px** → 正確。

### 4.3 y 軸方向

全部推導與驗證使用 OpenCV 影像座標（y 向下）。cv2 的正角度定義為「x 向右 / y 向上」數學座標系之逆時針；因影像 y 向下，**+3.0° 在畫面上呈順時針**。A_gt 線性部 `[[α, −β],[β, α]]` 在影像座標系下恰為 +3.0°（M_rot 線性部 `[[α, β],[−β, α]]` 的逆），與 AC3 的 `arctan2(H[1,0], H[0,0])` 約定一致 —— 不存在 y 軸方向造成的額外符號問題。

---

## 5. Part 5 — 兩種獨立方法（外加物理驗證）

**方法 A — 逐步幾何（不經矩陣合成）：** 對每個測試點獨立重算 `cos(3°)/sin(3°)` 與 r02/r12（第一原理），再逐點套用以 crop 平移 + 2×3 仿射公式 `p' = [α·x + β·y + r02, −β·x + α·y + r12]` 完成 crop → rotation 兩步。全程無 3×3 矩陣乘法合成。

**方法 B — 合成 homogeneous 矩陣：** 直接組裝 `A_gt = T(1800,0) @ M_rot⁻¹`（3×3，numpy `linalg.inv` 路徑），再對同一組點做 `A_gt · [p_D; 1]`。另以 §3.5 的 canonical 2×3 直接式獨立重組一次（無 3×3 逆）。

**一致性：** A 與 B 對 9 點的結果 max 差異 = 4.547e-13 px（float64 精度內一致）；方法 B 的兩條計算路徑差異 ≤ 1 ulp（8.9e-16，建議以 canonical 直接式為凍結來源）。

**方法 C（額外，獨立物理驗證）— 以 cv2.warpAffine 本體做像素級交叉驗證**（不使用任何手組矩陣）：黑 canvas 上放亮斑，用 spec 規定的同一個 `warpAffine` 調用，觀察亮斑實際落點：

| 測試 | 結果 | 預期 | 判定 |
|---|---|---|---|
| 3×3 亮斑於旋轉中心 (1100,1124) | peak (1100, 1123) | (1100, 1124) | 一致（plateau tie：3×3 區域全 255，映射偏移 < 0.05 px，(1100,1123) 與 (1100,1124) 皆為 255，argmax 取 row-major 先者；非映射錯誤） |
| 單點亮斑於 H(700,500) | peak (667, 521) | 方法 A 預測 (667.89, 521.79) | 偏差 (0.89, 0.79) px ≤ 1（INTER_LINEAR 內插抹開 + 整數像素離散） |
| 上列實際 peak 經 A_gt 映射回 image1 | (2499.15, 499.16) | (2500, 500) | 偏差 (0.85, 0.84) px，與上項一致（離散化誤差） |

結論：三種路徑（逐步、合成、物理 warp）互證；A_gt（修正公式）與實際 warp 行為一致至 ≤1 px 內插/離散容差，原公式與實際行為相差 123.51 px。

---

## 6. 原公式是否正確 — 結論

**不正確。** 已批准的 `A_gt_construction`（`[[r00, r01, r02 + 1800], [r10, r11, r12]]`）：

1. 違反 spec 自身 relationship 定義 `p_image1 = A_gt * p_image2`（它施作的是正向旋轉而非逆向映射）；
2. 無法通過 spec 自身的 AC2（4-corner reprojection：123.510 px ≥ 10 px）；
3. 無法通過 spec 自身的 AC3（implied angle −3.000000°，|Δ| = 6.000 ≥ 0.3°）；
4. 其平移項 `r02 + 1800 = 1742.682` 與正確值 `1860.333` 相差 117.65 px，線性部符號相反。

spec 內部自相矛盾：按原公式計算的 A_gt 會讓 B-S3 的 GT 檢查系統性地「失敗」（即使 pipeline 完全正確），即原公式下 B-S3 無可通過的解。

---

## 7. 建議修正公式（待使用者批准，未執行）

**B3 修正 — `task_b_panorama.json` B-S3 `ground_truth.A_gt_construction` 改為：**

```
A_gt_3x3 = T @ M_rot^-1, T = [[1,0,1800],[0,1,0],[0,0,1]];
if M_rot = [[r00,r01,r02],[r10,r11,r12]] (2x3, exact getRotationMatrix2D output):
A_gt_2x3 = [[r00, r10, -(r00*r02 + r10*r12) + 1800], [r01, r11, -(r01*r02 + r11*r12)]];
A_gt_3x3 = [A_gt_2x3; (0,0,1)] (column-vector convention; p_image1 = A_gt * p_image2)
```

**建議凍結 9 值（canonical float64，寫入 manifest）：**

```
[0.9986295347545738, −0.052335956242943835, 1860.3331265870377,
 0.052335956242943835,  0.9986295347545738,  −56.0291489313793,
 0.0, 0.0, 1.0]
```

**B3 修正 — `phase3_3_dataset_plan.md` §3 行 161 改為：**

```
A_gt_2x3 = [[r00, r10, -(r00*r02 + r10*r12) + 1800.0], [r01, r11, -(r01*r02 + r11*r12)]]
A_gt = [[…],[…],[0,0,1]]   # = T(1800,0) @ M_rot^-1  # FROZEN
```

**不變更項：** `relationship`、`recorded_in`、AC1–AC5、`< 10 px`、`< 0.3°`、M_rot 的 6 值凍結方式、B-S2/B-F3 全部 GT。修正只改 A_gt 的**構造公式文字**；修正後的 A_gt 使 spec 自身全部驗收門檻恢復可通過（1.42e-14 px / +3.000000°）。

**修正流程（依 S1 先例，待批准後執行）：** backup（`baseline/spec_edits_backup/` + SHA 記錄）→ 最小文字修改 → 重新 schema/重複鍵/一致性驗證 → 記錄前後 SHA → 更新 correction report。

---

## 8. 對既有 Dataset Plan 的影響

| 位置 | 影響 |
|---|---|
| plan §2.2（行 107） | 文字「composed A_gt (9 values) frozen in manifest」**不需改**（未含公式） |
| plan §3（行 161） | **需改**（與 task_b JSON 相同的錯誤簡寫） |
| plan §4 GT 表（行 214） | 不需改（引用 manifest 凍結值） |
| plan §6/§8 manifest 設計 | 不需改結構；manifest 將存入修正後的 9 值 |
| Generator（尚未建立） | 將採用修正公式 + 生成期 asserts（4-corner reprojection < 10 px、angle |Δ| < 0.3°、A·inv(A) = I）—— asserts 即 spec 自身驗收門檻，修正後 A_gt 可通過；若誤用原公式，asserts 會如預期 ABORT |
| 其他 case（B-S2、B-F3） | 已重驗證正確（0.0 px），**不受影響** |
| Phase 3.4 Benchmark | 若不修正，B-S3 的 GT 將使 harness 對正確 homography 產生最多 123.51 px / 6.0° 的系統性誤判 —— 修正是 B-S3 可被正確 benchmark 的前置條件 |

---

## 9. 是否需要 Specification Correction

**需要（B3）。** 範圍：`benchmark/task_b_panorama.json`（1 處文字）+ `reports/phase3_3_dataset_plan.md`（1 行），皆在 `phase3_benchmark/` 內，不觸及 A2/A3 保護範圍。本稽核**不構成**修改授權 —— 依 S1 先例等待使用者明確批准後再執行。

在 B3 未批准前，Generator Implementation **應停止**（Part 7）。

---

## 10. Git 與保護範圍檢查（收尾）

- HEAD 仍為 `bd55b34`；未 commit、未 push。
- 115/115 保護 SHA 不變；7 個 input 素材不變；6 個 M 不變。
- 5 份 spec 檔 SHA 在稽核前後一致（本報告寫入前已記錄，見 §1.3）。
- 本次稽核對磁盘的唯一寫入 = 本報告檔（Part 6 授權之 deliverable）。
- 未建立 `generate_datasets.py`；未生成任何 Dataset 檔案；`datasets/` 僅存在先前遺留的三個空目錄（§1 附註）。

---

## 附錄 A — 稽核腳本自我修正紀錄（透明度）

稽核過程中稽核腳本自身出現 2 個筆誤，均已修正並重新驗證（**皆非 spec 問題**）：
1. 第一原理 vs cv2 的比較清單第 5 元素誤寫（把 `c` 放進 `d` 的位置）→ 修正後 max |Δ| = 0.0。
2. B-F3 測試點 p2 座標誤用 −300 偏移（應為 −2100）→ 修正後 max error = 0.0 px（6 點）。

## 附錄 B — 環境

- Python 3.11.17（`/home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python`）
- cv2 5.0.0、numpy 2.x
- 全部數值以 float64 計算；凍結建議值取 canonical 直接式路徑（§3.5）
