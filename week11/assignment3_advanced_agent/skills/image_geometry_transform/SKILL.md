---
name: image_geometry_transform
version: "1.0"
description: >
  影像幾何轉換：resize、crop、rotate、perspective（自訂 3x3 透視矩陣）、
  align（相位相關平移對齊），輸出處理後影像與執行參數 JSON。
category: vision
entrypoint: scripts/geometry_transform.py
inputs:
  image: {type: image_path, required: true}
  op: {type: enum, required: true, values: [resize, crop, rotate, perspective, align]}
  output: {type: path, required: true}
  width: {type: int, required: false}
  height: {type: int, required: false}
  box: {type: string, required: false, format: "x,y,w,h"}
  angle: {type: float, required: false}
  matrix: {type: string, required: false, format: "h0,h1,...,h8 (3x3 row-major)"}
  ref: {type: image_path, required: false}
outputs:
  output_image: {type: image_path, required: true}
  result: {type: json, required: true}
---

# image_geometry_transform

## 何時使用
- 需要對**單張影像**做幾何操作時：縮放、裁切、旋轉、自訂透視變換。
- 兩張圖拼接前需要**平移粗對齊**（`align`，相位相關，決定性演算法）。
- 需要把影像調整到下游流程要求的尺寸/方向時。

## 何時不使用
- 要「估計兩圖間的完整透視對應（含旋轉+縮放+平移）並拼接」→ 用 Functions
  `detect_keypoints` → `match_features` → `estimate_homography` →
  `stitch_images`（RANSAC 同構估計 + 拼接是 Function 管線的職責，
  本 Skill 只做單圖操作與平移對齊，不重複該職責）。
- 要評估品質 → 用 Skill `image_quality_analysis` 或 Function `evaluate_stitch`。

## 安全契約（硬性）
- `--input` 原始檔**永遠不被修改**。
- `--output` 必填、必須與 input 不同、**已存在時拒絕**（不覆蓋）。
- 所有非法參數（尺寸 ≤ 0、box 出界、矩陣奇異/含 NaN/元素數不對）→
  回傳結構化錯誤 JSON，不崩潰。

## 輸入/輸出格式
- 輸入：BGR 圖片（JPG/PNG/...）+ 操作參數。
- 輸出 JSON（stdout 或 `--result-json`）：
```json
{
  "status": "ok",
  "op": "resize",
  "input": "<abs path>",
  "output": "<abs path>",
  "before": {"width": 4000, "height": 2248},
  "after": {"width": 1024, "height": 577},
  "params": {"width": 1024, "height": null, "box": null,
             "angle": null, "expand": true, "matrix": null, "ref": null},
  "translation": {"dx": 0.0, "dy": 0.0}
}
```
`translation` 僅在 `op=align` 時出現（`dx/dy` 為將 input 對齊到 ref 所需的平移，
單位 pixel，正數 = 向右/向下）。

## 實際使用範例

```bash
cd week11/assignment3_advanced_agent

# 1) resize：只給寬度，高度依比例
python skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg \
    --output workspace/output/resize_left_1024.jpg \
    --op resize --width 1024

# 2) crop：裁出左半部分
python skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg \
    --output workspace/output/crop_left.jpg \
    --op crop --box "0,0,2000,2248"

# 3) rotate：顺时针 90 度（expand 保留全部内容）
python skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg \
    --output workspace/output/rotate_left_90.jpg \
    --op rotate --angle 90

# 4) perspective：自訂 3x3 透視矩陣（此例為 10% x 軸剪切）
python skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg \
    --output workspace/output/persp_left.jpg \
    --op perspective --matrix "1,0.1,0,0,1,0,0,0,1"

# 5) align：把 align_input 平移對齊到 align_ref
python skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/align_input.jpg \
    --ref workspace/input/align_ref.jpg \
    --output workspace/output/aligned.jpg \
    --op align
```

Python API：
```python
from skills.image_geometry_transform.scripts.geometry_transform import run
result = run("in.jpg", "out.jpg", "resize", {"width": 1024})
```

## 如何解讀結果
- `status: ok` → 看 `after` 確認輸出尺寸；`align` 時 `translation` 是
  實際量測到的平移量（可與已知偏移量比較以驗證對齊精度）。
- `status: error` → 看 `error` 字段的具體原因（參數、邊界、奇異矩陣等）。

## 常見錯誤及處理
| 錯誤 | 原因 | 處理 |
|------|------|------|
| `input file not found` | 路徑錯誤 | 檢查 asset 路徑 |
| `output path must differ from input` | 試圖覆蓋原始檔 | 換輸出路徑（安全契約） |
| `refusing to overwrite existing output` | 輸出已存在 | 換新路徑 |
| `crop box out of bounds` | box 超出影像範圍 | 依 `before` 尺寸修正 box |
| `matrix is singular (det≈0)` | 3x3 矩陣不可逆 | 修正矩陣 |
| `matrix contains non-finite values` | NaN/Inf | 修正矩陣 |
| `exactly one of --width/--height` | resize 參數缺失/多餘 | 只給一個，另一個自動推導 |
| `offset ... exceeds sanity bound` | align 兩圖差異過大 | 確認 input/ref 是同一場景 |
