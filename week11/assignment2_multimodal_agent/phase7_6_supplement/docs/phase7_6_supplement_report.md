# EriXNet Phase 7.6 Supplement — Automated Voice & Real Image Validation Report

**Date:** 2026-11-26 · **Baseline before:** 673 passed / 1 skipped, 71/71 SHA-256, git A2 untracked (no tracked modifications)

> Google TTS 是合成語音，不是真人語音。本次結果僅能標記 **Synthetic Voice E2E**，**Human Voice E2E 維持 NOT RUN**。

---

## 1. 開發前檢查

- **Python:** 3.11.17（pytest venv：`erixnet_pytest_venv`；faster-whisper 1.2.1, cv2, soundfile, gTTS 2.5.4, ffmpeg 可用）
- **Regression baseline:** 673 passed, 1 skipped（Phase 7.6 完成時）
- **Frozen files SHA-256:** 71/71 PASS（`backup_phase76/phase76_baseline.sha256`）
- **Git:** `week11/assignment2_multimodal_agent/` 整個目錄 untracked；0 個 tracked 檔修改；未 commit/branch/stash
- **Frozen Core 狀態:** Phase 1–7.6 全部未動；本次所有產物只在 `phase7_6_supplement/` 與 tmp_path
- **網路:** google.com 與 commons.wikimedia.org 皆可達（TTS 產生 + 圖片下載用）

## 2. Google TTS 產生結果

**使用的 Google 服務:** gTTS 2.5.4（Python 套件，呼叫 Google Translate 公開 TTS 端點；非網頁操作、無繞過任何驗證）

| 檔案 | 內容 | 格式 | 長度 | Peak | RMS | 靜音 | SHA-256 (前16) |
|---|---|---|---|---|---|---|---|
| `voice_samples/google_tts/google_zh_original.mp3` | 請幫我拼接這兩張圖片，並評估拼接結果。 | MPEG_LAYER_III（原始格式保留） | 6.34 s | — | — | 否 | d41ae77d98ad85f5 |
| `voice_samples/google_tts/google_en_original.mp3` | Please stitch these two images and evaluate the result. | MPEG_LAYER_III | 3.79 s | — | — | 否 | 0faf23c1643d265c |
| `voice_samples/google_tts/google_zh_16k.wav` | 同上（Whisper 標準版） | WAV mono 16 kHz PCM_16 | 6.34 s | 0.6750 | 0.09556 | 否 | 927fd24f4e249b77 |
| `voice_samples/google_tts/google_en_16k.wav` | 同上 | WAV mono 16 kHz PCM_16 | 3.79 s | 0.6699 | 0.11405 | 否 | b287f4c5334cf935 |

原始檔未覆蓋；轉換用 ffmpeg（`-ac 1 -ar 16000 -c:a pcm_s16le`），僅轉格式、不修改內容。無截斷（duration 兩版一致）。

## 3. Whisper 測試結果（Phase 6 真實 WhisperSTT，未修改）

Model: whisper **small** · backend whisper · device **cpu** · compute **int8** · auto-detect language

| 語言 | Recognized text（原始輸出，未人工修改） | Detected lang | STT success | Inference |
|---|---|---|---|---|
| 中文 | `请帮我拼接这两张图片,并停估拼接结果。` | zh | True | 3.67 s |
| 英文 | `Please stitch these two images and evaluate the result.` | en | True | 2.52 s |

**中文照實記錄：** 1 字誤認——「評估」被認成「停估」（TTS 發音 píng gū 被 small 模型聽錯）。拼接意圖完整保留（「拼接這兩張圖片」正確），但評估意圖字串不在 `EVAL_WORDS`（評估/品質/evaluate/quality）中 → **agent 的 `wants_eval=False` → F7 不觸發**。依規範未把手動修正的文字傳入 Agent 冒充。

## 4. 真實圖片來源

**選定配對（通過預檢 + 完整 F1–F7）：**

| 項 | real_left.jpg | real_right.jpg |
|---|---|---|
| 檔案 | 台北市南京東路一段 - panoramio **(2)**.jpg | 台北市南京東路一段 - panoramio **(3)**.jpg |
| URL | `https://upload.wikimedia.org/wikipedia/commons/a/a8/台北市南京東路一段_-_panoramio_(2).jpg` | `https://upload.wikimedia.org/wikipedia/commons/0/0c/台北市南京東路一段_-_panoramio_(3).jpg` |
| 來源 | Wikimedia Commons（Category: Buildings in Taipei） | 同左 |
| 作者 | Tianmu peter（panoramio user 1154423） | 同左 |
| 授權 | **CC BY 3.0** | **CC BY 3.0** |
| 解析度 | 4000 × 2248 | 4000 × 2248 |
| SHA-256 | `a3b0dc6ecbdd8bac…df4f33f2b`（與 upstream 記錄一致） | `ffb8a6512a79a0a1…71cca392a454`（與 upstream 記錄一致） |
| 真實照片 | 是（非 AI 生成，未裁切/修改） | 是 |

**同場景驗證（視覺）：** 同一攝影師沿南京東路一段的 panoramio 連拍第 (2)、(3) 幀。兩幀共用同一街廓：左側帶樓層編號的灰塔、棕色辦公樓與綠色「鄭紹隆整形外科 5F」招牌、一樓店面（時尚魅力診所 / 彌滿韓國料理 / Diffa）；重疊約 40–50%。

**B4 預檢（凍結 F3/F4/F5）：** ORB keypoints 1500/1500 · good matches **116** · homography **成功** · inliers **71**

**被棄候選（照實記錄，未硬湊）：**
- `Tai Streets at the Nike Chi-League (1)(2)`（CC BY-SA 3.0）：同場景但人物移動 + 視角位移 → 完整 Agent 執行時 F6 **退化同構矩陣**（canvas 36312×21158 = 768 MP > 40 MP 上限）→ 棄用
- `Sun Moon Lake, Nantou, Dec 2024 (1)-(4)`（CC BY-SA 4.0）：inliers ≤ 10，重疊不足
- 中正紀念堂建築類 8 張暴力配對：最佳 inliers=6；其他連號系列：≤ 11 → 皆不足

## 5. Real Image E2E（任務 C）— **PASS**

任務文字：「請幫我拼接這兩張圖片，並評估拼接結果。」· 正式 Registry chain（ReActAgent → Logging → ValidatingCached → Cached → ToolRegistry + CacheManager + ICM + TaskLogger）

- 工具序（Agent 真實紀錄）：`inspect_image ×2 → detect_keypoints ×2 → match_features → estimate_homography → stitch_images → evaluate_stitch`（F1–F7 全數實際執行）
- keypoints 1500/1500 · good matches 116 · homography success · inliers 71
- **Panorama:** 4000 × 2378，**可解碼**（copy: `outputs/real_image_c_panorama.png`）
- **F7:** `quality_pass=True`, `panorama_valid=True`, panorama 9,512,000 px, overlap 5,049,805 px, valid_pixel_coverage 0.9602, inlier_ratio 0.6121, 4/4 gates（nonempty / min_good_matches / min_inlier_ratio / min_panorama_pixels）全過
- TaskStateMachine 終態 **COMPLETED** · JSONL 18 events 完整
- 輸出檔案存在且可讀

## 6. Synthetic Voice + Real Image E2E（任務 D）

完整鏈：Google TTS WAV → Whisper small → recognized text（**原樣**傳入）→ UnifiedRequest → ICM → Orchestrator → ReActAgent → F1–F7 → Panorama → F7 → ResponseFormatter → **eSpeak TTS** → 回覆 WAV。未用 FakeSTT。

### 6a. 中文（google_zh_16k.wav）— **PARTIAL**

- Whisper: `请帮我拼接这两张图片,并停估拼接结果。`（zh, success）
- Agent 工具序：F1×2 → F3×2 → F4 → F5 → F6（**無 F7**——ASR「停估」不含 EVAL_WORDS 任一詞；未手動補文字）
- Panorama 4000×2378 產生且可解碼（`outputs/voice_d_zh_panorama.png`）
- eSpeak 回覆 WAV 產生且可解碼 PCM_16（`outputs/voice_d_zh_response.wav`），speech_text 正確描述 panorama
- 終態 COMPLETED · JSONL 15 events
- **判定 PARTIAL 原因：** 完整語音迴路成功，但 F7 因真實 ASR 誤認而未觸發——這是 small 模型對「評估」發音的真實限制，照實記錄

### 6b. 英文（google_en_16k.wav）— **PASS**

- Whisper: `Please stitch these two images and evaluate the result.`（en, success，逐字正確）
- Agent 工具序：**F1×2 → F3×2 → F4 → F5 → F6 → F7 全數執行**
- F7: `quality_pass=True`（metrics 同 §5）
- Panorama 4000×2378 可解碼（`outputs/voice_d_en_panorama.png`）
- eSpeak 回覆 WAV PCM_16 可解碼（`outputs/voice_d_en_response.wav`），speech_text 含「品質評估 quality_pass=True」
- 終態 COMPLETED · JSONL 17 events
- 十項確認全過：Whisper 真讀 Google TTS 音訊、非 FakeSTT、辨識文字符合任務、Agent 真執行、真實照片、panorama 真產生、F7 真評估、TTS 真產生、輸出可解碼、JSONL 完整

## 7. 穩定性（任務 E）— **PASS**

| 測試 | 結果 |
|---|---|
| 中文音訊 + 真圖 ×2 連續 | 2/2 success、COMPLETED、panorama 可解碼、TTS OK |
| task_id 隔離 | 4 個任務 4 個不同 task_id，各自獨立 JSONL |
| 不同輸出路徑 | 各任務 tmp 環境獨立；兩 panorama 路徑不同且皆存在 |
| 英文音訊重跑 | success、含 F7、panorama 可解碼 |
| 前一任務失敗（E_IMG_NOT_FOUND）後再執行 | 下一任務（英文語音 E2E）success |
| Cache（registry 級同參數） | call1=miss（key re-anchoring：存檔時檔案不存在→路徑 key；檔案存在後→內容 key）、call2=**HIT**、同一 panorama、可解碼 |
| 輸出覆蓋 | 未發生（每任務獨立 run_id/panorama 檔名） |

未驗證 thread safety → **不宣稱並行執行**。

## 8. 回歸測試

- 新增 pytest 測試數：**0**（本次為獨立驗收腳本，位於 scratch 與 `phase7_6_supplement/outputs/`，未放入 `tests/`，不計入回歸）
- 完整 regression：**673 passed, 1 skipped, 0 failed**（與 baseline 完全一致）

## 9. SHA-256

- 執行後 **71/71 frozen files 全部一致**（0 漂移）

## 10. 最終判定

| 項目 | 判定 |
|---|---|
| Google TTS Generation | **PASS** |
| Chinese Whisper STT | **PARTIAL**（辨識成功、意圖基本完整，1 字誤認「停估」導致 F7 未觸發；原始輸出照實記錄） |
| English Whisper STT | **PASS**（逐字正確） |
| Real Image E2E | **PASS**（F1–F7 全執行、panorama 4000×2378 可解碼、F7 全 gates 通過） |
| Synthetic Voice + Real Image E2E | **PARTIAL**（英文全鏈 PASS；中文因真實 ASR 誤認缺 F7，未以手動文字冒充） |
| Fake E2E | **PASS**（7.5 f01 在 673 regression 內通過） |
| Reliability | **PASS**（§7 全數通過） |
| Frozen Core | **PASS**（71/71 SHA-256；git 無 tracked 修改；無污染） |
| Human Voice E2E | **NOT RUN**（無真人錄音；依規範不得以合成音代替） |

### 發現（記錄，未修改 frozen core）

1. **Whisper small 對「評估」的發音辨識不穩**（píng gū → 停估）：zh 語音任務若要可靠觸發 F7，需更大模型或真人語音樣本。這是模型能力事實，非程式缺陷。
2. **panoramio 連拍系列是可靠的同場景配對來源**；basketball 事件照（移動主體）即使 inlier 夠也會在 F6 產生退化同構矩陣——F6 的 canvas 上限保護按設計正確攔截。

---

## 檔案清單（`phase7_6_supplement/`）

```
phase7_6_supplement/
├── voice_samples/google_tts/
│   ├── google_zh_original.mp3   (Google TTS 原始輸出)
│   ├── google_en_original.mp3
│   ├── google_zh_16k.wav        (Whisper 標準版 16k mono PCM_16)
│   └── google_en_16k.wav
├── images/real/
│   ├── real_left.jpg            (CC BY 3.0, SHA 驗證一致)
│   ├── real_right.jpg
│   ├── provenance.json          (URL/授權/作者/SHA/同場景記錄/被棄候選)
│   └── _numbered_best.json      (候選配對預檢原始數據)
├── outputs/
│   ├── real_image_c_panorama.png / real_image_c.json
│   ├── voice_d_zh_panorama.png / voice_d_zh_response.wav / voice_d_zh.json
│   ├── voice_d_en_panorama.png / voice_d_en_response.wav / voice_d_en.json
│   └── task_e_results.json
└── docs/
    └── phase7_6_supplement_report.md  (本文件)
```

**停止：** 依規範，本補充完成後立即停止；不開始 Phase 8、不修改 frozen core、不製作 UI。Human Voice E2E 仍待真人錄音樣本。
