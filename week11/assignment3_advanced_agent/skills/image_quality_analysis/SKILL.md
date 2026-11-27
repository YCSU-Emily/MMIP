---
name: image_quality_analysis
version: "1.0"
description: >
  影像品質分析：解析度、亮度、對比、銳利度（Laplacian 變數）、噪聲估計、
  模糊評估，輸出客觀 JSON 報告與結論。
category: vision
entrypoint: scripts/quality_analysis.py
inputs:
  image: {type: image_path, required: true}
  output_json: {type: path, required: false}
outputs:
  report: {type: json, required: true}
---

# image_quality_analysis

## 何時使用
- 需要評估**任意單張影像**的拍攝/處理品質時（原始照片、合成結果、處理後影像）。
- 拼接前想確認輸入影像是否太暗、太模糊或噪聲過高（品質門禁）。
- 需要**客觀、可重現**的品質數字（供報告或驗證）時。

## 何時不使用
- 要評估「兩張圖拼接結果的透視一致性 / inlier 比例」→ 用 Function
  `evaluate_stitch`（它是拼接專用 4-gate 評估，本 Skill 不重複該職責）。
- 只需要圖片形狀/通道等基本屬性 → 用 Function `inspect_image`（更輕量）。
- 任務是修圖（去噪、增強）→ 本 Skill 只分析不修改。

## 輸入格式
- `image`：存在且可解碼的圖片路徑（JPG/PNG/BMP/TIFF；灰階或 BGR 皆可）。
- `output_json`（可选）：JSON 報告輸出路徑；**檔案已存在時拒絕覆蓋**。

## 如何執行
```bash
python skills/image_quality_analysis/scripts/quality_analysis.py \
    --input /path/to/image.jpg \
    --output-json /path/to/report.json
```
Python API：
```python
from skills.image_quality_analysis.scripts.quality_analysis import analyze_image
report = analyze_image("/path/to/image.jpg")
```
回傳值/ stdout 都是同一個 JSON dict（`status: ok` 或 `status: error`）。
退出碼：0=ok，1=分析錯誤，2=用法錯誤。

## 輸出格式（JSON 報告）
```json
{
  "status": "ok",
  "image": "<abs path>",
  "resolution": {"width": 4000, "height": 2248, "megapixels": 8.992},
  "brightness": {"mean": 120.5, "p95": 231.2, "low_light": false},
  "contrast":   {"std": 55.1, "low_contrast": false},
  "sharpness":  {"laplacian_var": 210.4, "blur": false, "blur_threshold": 100.0},
  "noise":      {"sigma_est": 3.21, "high_noise": false, "noise_threshold": 25.0},
  "verdict":    {"pass": true, "issues": []},
  "thresholds": {"blur_laplacian_var": 100.0, "low_light_mean": 40.0,
                 "low_contrast_std": 20.0, "high_noise_sigma": 25.0}
}
```
全部數值由像素實際計算（Laplacian 變數 + Immerkaer MAD 噪聲估計器），
**不是固定假數值**。

## 如何解讀結果
- `verdict.pass == false` 時看 `verdict.issues`：
  - `blur`：Laplacian 變數 < 100，影像失焦/嚴重模糊，不建議直接拼接。
  - `low light`：灰階均值 < 40，太暗，特徵點品質會大幅下降。
  - `low contrast`：灰階標準差 < 20，對比不足。
  - `high noise`：sigma > 25，噪聲過高。
- 單一 issue 不代表任務必敗（例如輕微噪聲仍可拼接），由 Agent 依任務判斷。

## 常見錯誤及處理
| 錯誤 | 原因 | 處理 |
|------|------|------|
| `file not found` | 路徑不存在 | 檢查上游 asset 路徑 |
| `not a decodable image` | 檔案損壞/不是圖片 | 換輸入或回報任務不可行 |
| `refusing to overwrite existing report` | output_json 已存在 | 換新路徑（本 Skill 永不覆蓋） |
| 退出碼 2 | 參數錯誤 | 檢查 `--input` 必填參數 |
