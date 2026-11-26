# EriXNet Phase 7.6 — Final Human Voice E2E Validation Report

**Date:** 2026-11-26 · **Baseline before:** 673 passed / 1 skipped · 71/71 SHA-256 PASS

本次使用使用者提供的 3 段真人 MOV 錄音，完成 MOV 抽取 → Whisper STT → 正式 EriXNet Agent → F1–F7 → eSpeak TTS 的完整真人語音端到端驗收。Whisper 原始文字一律照實傳入，未做任何人工修正。

---

## A. Environment

| 項 | 值 |
|---|---|
| Python | 3.11.17（`erixnet_pytest_venv`） |
| FFmpeg / FFprobe | 6.1.1-3ubuntu5 |
| faster-whisper | 1.2.1（model: Systran/faster-whisper-small，本地已安裝，未重新下載；device=cpu, compute=int8, backend=whisper） |
| eSpeak-NG | 1.51（`/usr/bin/espeak-ng`） |
| soundfile | 0.14.0 · numpy 就緒 |
| 正式架構 | VoiceGateway → UnifiedRequest → ICM → EriXNetOrchestrator → ReActAgent（formal registry chain + CacheManager + TaskLogger） |

## B. Human Voice Source（MOV Discovery）

搜尋 `phase7_6_supplement/voice_samples/human/`，找到 **3 個 MOV**，全部保留原始檔：

| MOV | 大小 (bytes) | SHA-256 | 影像串流 | 音訊串流 | 長度 |
|---|---|---|---|---|---|
| `human_en_command.mov` | 2,175,966 | `7a85fdd3…9ce784` | index 0: hevc 6.54s | **index 1: aac 48 kHz stereo 6.54s**；index 2: unknown 4ch（已記錄、未採用） | 6.54s |
| `human_zh_command.mov` | 1,913,747 | `8ee240c2…e3974520` | index 0: hevc 5.34s | **index 1: aac 48 kHz stereo 5.34s**；index 2: unknown 4ch（已記錄、未採用） | 5.34s |
| `human_zh_natural.mov` | 2,137,503 | `9197f1ec…ed5319` | index 0: hevc 7.53s | **index 1: aac 48 kHz stereo 7.53s**；index 2: unknown 4ch（已記錄、未採用） | 7.53s |

**3/3 MOV 含有有效音訊串流**（iPhone 風格 MOV：HEVC 影片 + AAC 音訊；第二條 unknown 4-channel 音訊串流已依規範記錄，採用第一條主要 AAC 串流 `-map 0:a:0`，非靜默忽略）。

## C. Audio Conversion

FFmpeg 命令（3 檔同型）：`ffmpeg -i <in.mov> -map 0:a:0 -vn -ac 1 -ar 16000 -c:a pcm_s16le -n <out.wav>`（`-n` 不覆蓋模式；無降噪/剪輯/增強）

| 輸出 WAV | 取樣率 | 聲道 | 編碼 | 長度 | SHA-256 |
|---|---|---|---|---|---|
| `converted/human_en_command_16k.wav` | 16,000 | 1 (mono) | PCM_16 LE | 6.548 s | `300aac7f…a1d8b` |
| `converted/human_zh_command_16k.wav` | 16,000 | 1 (mono) | PCM_16 LE | 5.353 s | `61a00847…76303` |
| `converted/human_zh_natural_16k.wav` | 16,000 | 1 (mono) | PCM_16 LE | 7.551 s | `2be8eab0…7ed7b` |

**3/3 轉換成功**，輸出位於獨立 `converted/` 目錄，原始 MOV 未覆蓋、未刪除（SHA-256 前後一致）。

## D. Audio Quality（`outputs/human_voice/audio_quality/human_voice_quality_stt.json`）

| WAV | Peak | RMS | 全靜音 | 近 clipping | 截斷 | 可解碼 |
|---|---|---|---|---|---|---|
| human_en_command_16k | 0.21286 | 0.022876 | 否 | 否（≥0.999 樣本數 0） | 否 | 是 |
| human_zh_command_16k | 0.16217 | 0.023261 | 否 | 否 | 否 | 是 |
| human_zh_natural_16k | 0.186951 | 0.022555 | 否 | 否 | 否 | 是 |

3/3 音訊品質合格（真人語音幅度正常、無靜音、無削波）。

## E. Whisper STT（Phase 6 真實 WhisperSTT，非 FakeSTT）

| 錄音 | 原始辨識文字（逐字保留，未修正） | 語言 | success | 推理時間 |
|---|---|---|---|---|
| human_en_command | `Please stitch these two images and evaluate the stitching quality.` | en | True | 3.35 s |
| human_zh_command | `请帮我拼接这两张图片并评估拼接结果` | zh | True | 2.78 s |
| human_zh_natural | `我想把這兩張照片合併成一張全景圖然後幫我檢查拼接品質` | zh | True | 2.85 s |

**語言判定全部來自 Whisper 原始輸出**（非檔名推斷）。3 段均表達明確拼接意圖，可進入完整 Agent E2E。

**重要照實記錄：** `human_zh_command` 被 Whisper 認成**簡體**「评估」，而 agent 凍結的 `EVAL_WORDS = ("評估", "品質", "evaluate", "quality")` 僅含**繁體**「評估」→ `wants_eval=False` → F7 不觸發。依規範未修改 EVAL_WORDS、未人工補字，該段標 PARTIAL。

## F. Agent E2E（真實照片 real_left/right.jpg，SHA 執行前已記錄，未重新下載/裁切/修改）

每段獨立 task_id、獨立 tmp 輸出目錄、獨立 JSONL；正式 Registry chain；Whisper 原始文字照實傳入。

### F1. human_en_command — **PASS**
- task_id `5d8afeaa…` · 工具序：inspect ×2 → detect_keypoints ×2 → match_features → estimate_homography → stitch_images → **evaluate_stitch**（F1–F7 全執行）
- Panorama 4000×2378 可解碼（`outputs/human_voice/human_en_command_panorama.png`）
- F7: `quality_pass=*** metrics 完整（9,512,000 px、coverage 0.9602、inlier_ratio 0.6121、4/4 gates）
- 終態 COMPLETED · JSONL 17 events（`logs/human_voice/human_en_command.jsonl`）

### F2. human_zh_command — **PARTIAL**
- task_id `23242e05…` · 工具序：F1×2 → F3×2 → F4 → F5 → F6（**無 F7**，原因見 §E：簡體「评估」不在 EVAL_WORDS）
- Panorama 4000×2378 可解碼（`outputs/human_voice/human_zh_command_panorama.png`）· F1–F6 成功證據保留
- 終態 COMPLETED · JSONL 15 events · 依規範標 PARTIAL（未強制呼叫 F7、未改辨識文字）

### F3. human_zh_natural — **PASS**
- task_id `c7e7126d…` · 工具序：F1×2 → F3×2 → F4 → F5 → F6 → **evaluate_stitch**（F1–F7 全執行；「全景/拼接/品質」同時命中 stitch 與 eval 意圖）
- Panorama 4000×2378 可解碼（`outputs/human_voice/human_zh_natural_panorama.png`）
- F7: `quality_pass=*** metrics 完整 · 終態 COMPLETED · JSONL 17 events

## G. TTS（eSpeak-NG 1.51）

| 錄音 | 回覆 WAV | 取樣率/編碼 | 長度 | 可解碼 | speech 摘要 |
|---|---|---|---|---|---|
| human_en_command | `human_en_command_response.wav` | 22050 / PCM_16 | 35.28 s | 是 | 「拼接完成：panorama 4000x2378…品質評估 quality_pass=True…任務已完成」 |
| human_zh_command | `human_zh_command_response.wav` | 22050 / PCM_16 | 19.46 s | 是 | 「拼接完成：panorama 4000x2378…任務已完成」 |
| human_zh_natural | `human_zh_natural_response.wav` | 22050 / PCM_16 | 21.42 s | 是 | 「拼接完成：panorama 4000x2378…品質評估 quality_pass=True…任務已完成」 |

3/3 eSpeak 回覆 WAV 真正產生且可解碼。

## H. Reliability（重複執行）

重跑 **human_zh_natural**（首次 E2E PASS 的一段）：
- 新 task_id `27a32e6c…`（與首次 `c7e7126d…` 不同）· 獨立輸出目錄與 JSONL（17 events）
- F1–F7 全執行、F7 pass、panorama 可解碼、TTS PCM_16
- 原始 WAV / MOV / 照片 / 首次 panorama 未被覆蓋（SHA 前後一致）
- Registry 級 cache：同參數 call1=**miss**（key re-anchoring 行為，與 7.6 核心文件一致）、call2=**HIT**、同一 panorama
- 未驗證 thread safety → 不宣稱並行執行

## I. Regression

- 新增 pytest 測試數：**0**（獨立驗收腳本 + 證據檔，未放入 `tests/`）
- 完整 regression：**673 passed, 1 skipped, 0 failed**（與 baseline 完全一致，49.4s）

## J. Frozen Core

- **71/71 frozen files SHA-256 全部一致**（執行後驗證，0 漂移）
- Git：`week11/assignment2_multimodal_agent/` 仍為 untracked；**0 個 tracked 修改**；未 commit/branch/stash
- 污染檢查：`data/input`、`images`、`cache_data` 皆空（0/0/0）；`outputs/audio` 無新增；舊 supplement 輸出（3 panorama + 2 response WAV + real_image_c）全部原樣
- 3 個原始 MOV SHA-256 執行前後一致（未刪除、未重新編碼）
- 新增檔案全部位於允許的獨立目錄：`voice_samples/human/converted/`、`outputs/human_voice/`、`logs/human_voice/`、`docs/`

## K. Final Acceptance Matrix

| Item | Result |
|---|---|
| MOV Discovery | **PASS**（3/3 找到並 ffprobe 驗證） |
| Audio Extraction | **PASS**（3/3 有效 AAC 音訊串流；無 NO_AUDIO_STREAM） |
| WAV Conversion | **PASS**（3/3 16 kHz mono PCM_16，SHA 記錄） |
| Audio Quality | **PASS**（3/3 非靜音、無 clipping、可解碼） |
| Human Whisper STT | **PASS**（3/3 success；文字照實保留，未修正） |
| Human Voice + Real Image E2E | **PARTIAL**（2/3 完整 PASS：en_command、zh_natural；1/3 PARTIAL：zh_command 因簡體「评估」未命中凍結 EVAL_WORDS 而缺 F7，未以人工方式補足） |
| F1–F7 | **PARTIAL**（en_command 與 zh_natural 全 F1–F7 執行；zh_command F1–F6） |
| F7 Evaluation | **PASS**（2/2 觸發的 case 皆 quality_pass=*** metrics 完整） |
| eSpeak TTS | **PASS**（3/3 回覆 WAV 產生且可解碼） |
| Repeated Execution | **PASS**（zh_natural 二次執行全過；cache HIT 驗證） |
| Regression | **PASS**（673 passed, 1 skipped, 0 failed） |
| Frozen Core | **PASS**（71/71 SHA-256；0 tracked 修改；無污染） |

### 發現（記錄，未修改 frozen core）

1. **EVAL_WORDS 僅含繁體**：Whisper 對真人中文常輸出簡體（「评估」），而凍結 agent 的評估關鍵詞為繁體「評估」。這是 frozen core 的既有語言對齊限制——真人中文指令若要穩定觸發 F7，建議 Phase 8 納入簡繁雙關鍵詞（屬 Phase 8 範圍，本次未動）。
2. **自然口語觸發路徑有效**：含「全景/品質」的自然口語（zh_natural）完整觸發 F1–F7，顯示意圖分類對口語有一定容忍度。

---

## 檔案清單（新增）

```
phase7_6_supplement/
├── voice_samples/human/
│   ├── *.mov                      (原始 3 檔，未動)
│   └── converted/
│       ├── human_en_command_16k.wav
│       ├── human_zh_command_16k.wav
│       └── human_zh_natural_16k.wav
├── outputs/human_voice/
│   ├── audio_quality/human_voice_quality_stt.json
│   ├── human_e2e_results.json
│   ├── human_repeat_results.json
│   ├── {en_command,zh_command,zh_natural}_panorama.png
│   └── {en_command,zh_command,zh_natural}_response.wav
├── logs/human_voice/
│   └── {en_command,zh_command,zh_natural}.jsonl
└── docs/
    └── phase7_6_human_voice_report.md  (本文件)
```

**停止：** 依規範，本次完成後立即停止；未開始 Phase 8、未修改 Frozen Core、未 commit、未製作 GUI。
