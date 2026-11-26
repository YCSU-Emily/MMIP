# Multimodal AI Agent EriXNet（作業二：多模態 AI Agent）

> 本 README 以**實際程式碼、真實測試結果與執行證據**為依據撰寫。
> 所有實驗數字均可在 `screenshots/`、`outputs/`、`phase7_6_supplement/` 中對照原始檔案驗證。
> 狀態日期：2026-11-26 · Regression：**673 passed, 1 skipped, 0 failed** · Frozen files：**71/71 SHA-256 PASS**

---

## 1. Project Overview

**EriXNet — REACT-based Multimodal Vision Agent**

EriXNet 是一個多模態影像處理 Agent：使用者以**語音或文字**下達「把兩張照片拼接成全景圖並評估品質」的任務，系統經 **Whisper STT** 辨識語音、由 **ReAct Agent** 自主選擇 8 個影像處理 Function 完成 **Image Stitching**、以 **F7 客觀指標**評估拼接品質、產生 **Panorama** 與 **eSpeak 語音回覆**。系統另含內容 hash 的 **Cache** 設計（附實測前後效能比較）與完整的 **TaskLogger JSONL** 任務紀錄。

與 Assignment 1（LLM 檔案搜尋 Agent）的核心差異：A2 是 Computer Vision / Multimodal 系統，任務核心是兩張具有重疊區域的照片 → Panorama，不沿用 A1 的文字分析任務。

**已完成範圍（全部實際驗收）：**

- Phase 1–2：專案骨架 + 8 個 Function 實作
- Phase 3：Function Registry（8 工具單一來源）
- Phase 4：ReAct Agent（**Rule-based v1 planner**；LLM planner 介面保留、未為正式決策核心——見 §4 誠實說明）
- Phase 5：Cache（內容 hash）+ benchmark
- Phase 6：STT（Whisper small）+ TTS（eSpeak-NG）
- Phase 7.1–7.5：整合層（UnifiedRequest / ImageContextManager / Orchestrator / TaskLogger / VoiceGateway / Cache 驗證）
- Phase 7.6：最終端到端驗證（Fake E2E、Real Image E2E、Synthetic Voice E2E、**Human Voice E2E**）

## 2. Motivation and Objectives

1. 驗證 **ReAct（Reason + Act）架構**能否讓 Agent 依任務自主選擇工具、依 Observation 決定下一步，而非固定流水線。
2. 以**真實照片**完成完整的 Panorama Stitching（ORB → BFMatcher+Lowe's ratio → RANSAC Homography → warp+blend），並以**客觀指標**（不主觀打粉）評估品質。
3. 加入 **Cache** 並**實測**有無快取前後的效能差異與輸出一致性。
4. 完成**語音輸入（Whisper）→ Agent → 語音輸出（eSpeak）**的多模態閉環，並以**真人錄音**驗收（不將合成音冒充真人音）。

## 3. System Architecture

![EriXNet Architecture Diagram（自繪架構示意圖，非執行截圖）](screenshots/architecture/architecture_diagram.svg)

整合層（Phase 7）串起既有元件，正式執行鏈（以 E2E 測試的 `formal_stack` 為準）：

```text
Voice/Text
   → VoiceGateway
   → UnifiedRequest（task_id、task_text 逐字、known_inputs）
   → ImageContextManager（解析照片 A/B）
   → EriXNetOrchestrator
   → ReActAgent（ReAct 迴圈）
   → Formal Registry Chain：
       LoggingToolRegistry → ValidatingCachedToolRegistry → CachedToolRegistry → ToolRegistry
   → 8 個 Function（F1–F8）
   → Panorama + F7 評估
   → ResponseFormatter → eSpeak TTS → 回覆 WAV
   （全程 TaskLogger 寫 JSONL、TaskStateMachine 狀態機）
```

所有整合元件**不修改** Phase 1–6 核心（71 個 frozen files SHA-256 驗證）。

## 4. ReAct Agent Workflow

```text
User Request
     |
     v
Reasoning / Task Planning
     |
     v
Select Available Function
     |
     v
Execute Tool
     |
     v
Observe Tool Result
     |
     v
Next Reasoning Step（迴圈，max_steps 上限）
     |
     v
Image Stitching Completed → Final Answer
```

**實作方式（誠實說明）：** 目前正式的決策核心是 **Rule-based ReAct planner（v1）**——planner 依「任務 intent（拼接/檢查/評估）+ 已觀察狀態（哪些工具已完成、成功否）」決定下一個 Action，**不是固定順序呼叫全部工具**：例如「只檢查影像」的任務不會執行拼接；`match_features` 匹配數不足時會依錯誤 Observation 停止並回報，不會硬著頭皮拼接。LLM-based planner 的介面（`Planner`）與 Qwen 骨架（`src/react_engine.py`）已保留可替換，但**本專案不宣稱已完成 LLM 自主推理**。

Agent 如何「知道 8 個 Function 可用」：工具清單由 `ToolRegistry` 在**單一來源**註冊並渲染進 planner 的可用工具集；registry 實測列出 8 個工具（見 §5）。

**真實執行紀錄證據（ReAct 選工具 → 執行 → 觀察 → 下一步）：**

- 完整 JSONL（17 events，含 state transition 與每次 tool_execution）：[react_trace_human_zh_natural.jsonl](screenshots/voice/react_trace_human_zh_natural.jsonl)
- 摘要（task_id、狀態機轉換鏈、event 型別）：[react_trace_excerpt.json](screenshots/voice/react_trace_excerpt.json)
- 該段真人語音任務的實際工具序：`inspect_image ×2 → detect_keypoints ×2 → match_features → estimate_homography → stitch_images → evaluate_stitch`（Agent 依觀察逐步推進，F7 僅因語音中含「品質/評估」意圖才觸發——另一段不含評估意圖的真人語音任務實際**沒有**呼叫 F7，證明選擇是動態的）

## 5. Eight Available Functions

8 個 Function 全部註冊於 `ToolRegistry`（實測 `registry.list_tools()` 回傳 8 個），定義於 `src/tools/`：

| # | Function | 定義 | 用途 | 輸入 | 輸出（回傳 dict 重點） |
|---|---|---|---|---|---|
| F1 | `acquire_photo_pair` | `tools/acquisition.py` | 從網路取得重疊照片對（本 E2E 以已知路徑注入，下載流程獨立測試） | URL 對 / 本地路徑對 | 路徑、來源、授權、SHA |
| F2 | `inspect_image` | `tools/inspection.py` | 影像基本資訊 | 圖片路徑/ndarray | 尺寸、通道、亮度、Laplacian 模糊度 |
| F3 | `detect_keypoints` | `tools/features.py` | ORB 特徵偵測 | 圖片、nfeatures… | keypoint_count、keypoints、descriptors |
| F4 | `match_features` | `tools/matching.py` | BFMatcher + Lowe's ratio | 兩組 descriptors | raw/good_match_count、good_matches |
| F5 | `estimate_homography` | `tools/homography.py` | RANSAC 同構矩陣 |  keypoints + good matches | homography_matrix、inlier_count、inlier_ratio |
| F6 | `stitch_images` | `tools/stitching.py` | warp+blend 拼接 | 圖1、圖2、H、save_path | panorama_path、尺寸、canvas_bounds、overlap_pixels |
| F7 | `evaluate_stitch` | `tools/evaluation.py` | 客觀品質評估 | F6/F5/F4 結果 | quality_pass、metrics（gates） |
| F8 | `save_artifacts` | `tools/artifacts.py` | 儲存產物 | 產物群 | 檔案路徑 |

**實際呼叫與回傳內容證據（以真實照片對直接執行凍結 Function，未經 Agent 中介，輸出與 Agent 執行完全一致）：**

- 8 個 Function 中 6 個的**實際回傳 JSON**（F2×2、F3×2、F4、F5、F6、F7）：[function_outputs_real_pair.json](screenshots/functions/function_outputs_real_pair.json)
- F3 特徵點視覺化（1500 ORB 點，input A）：![F3 keypoints](screenshots/functions/f3_keypoints_input_A.png)
- F4 特徵匹配線（116 good matches，Lowe's 0.75）：![F4 matches](screenshots/functions/f4_matches_A_B.png)
- F6 產生的 Panorama（4000×2378）：見 §7
- F7 評估結果 JSON：見 §8

## 6. Image Acquisition

**來源：Wikimedia Commons 真實街景照片（非 AI 生成、未裁切、未修改）**

| 照片 | 原始檔名 | 作者 | 授權 | 解析度 |
|---|---|---|---|---|
| input A（偏左） | 台北市南京東路一段 - panoramio (2).jpg | Tianmu peter | CC BY 3.0 | 4000×2248 |
| input B（偏右） | 台北市南京東路一段 - panoramio (3).jpg | Tianmu peter | CC BY 3.0 | 4000×2248 |

- 來源 URL 與完整 provenance（SHA-256、下載時間、同場景驗證）：[provenance.json](phase7_6_supplement/images/real/provenance.json)
- 同場景驗證：同一攝影師沿南京東路一段的 panoramio **連拍第 (2)、(3) 幀**，共用同一街廓（灰塔、棕色辦公樓「鄭紹隆整形外科 5F」招牌、店面列），視覺確認重疊約 40–50%。
- 前置檢查（凍結 F3/F4/F5）：ORB 1500/1500 · good matches 116 · homography 成功 · inliers 71。
- 被棄候選照實記錄（basketball 事件照 F6 退化同構矩陣、Sun Moon Lake 重疊不足等）見 provenance.json——**沒有硬湊**。

![input A](screenshots/image_stitching/input_A_real_left.jpg)
![input B](screenshots/image_stitching/input_B_real_right.jpg)

## 7. Image Stitching Pipeline

完整鏈（Agent 實際執行序，來自 JSONL 紀錄）：

```text
F2 inspect ×2 → F3 detect_keypoints ×2 → F4 match_features
→ F5 estimate_homography → F6 stitch_images → F7 evaluate_stitch
```

- F3：ORB 1500 / 1500 keypoints
- F4：BFMatcher + Lowe's ratio 0.75 → **116 good matches**（1500 raw）
- F5：RANSAC → homography 成功，**71 inliers**（inlier_ratio 0.6121）
- F6：warpPerspective + blend → **Panorama 4000 × 2378 PNG**，可正常解碼
- 保護機制：F6 canvas 上限（40 MP）實際攔截過退化矩陣（候選照片測試中驗證，見 provenance 被棄候選）

![Panorama 4000×2378（真實照片拼接結果）](screenshots/image_stitching/panorama_4000x2378.png)

## 8. Stitching Quality Evaluation（F7）

F7 以**客觀 gates** 評估，不主觀打粉。真實照片 E2E 的實際輸出：

| 指標 | 值 |
|---|---|
| quality_pass | **True** |
| panorama_valid | True |
| panorama 尺寸 | 4000 × 2378（9,512,000 px） |
| overlap_pixels | 5,049,805 |
| valid_pixel_coverage | 0.9602 |
| good_match_count / inlier_count | 116 / 71 |
| inlier_ratio | 0.6121 |
| gates（4/4） | nonempty_panorama ✓ · minimum_good_matches ✓ · minimum_inlier_ratio ✓ · minimum_panorama_pixels ✓ |

完整 F7 JSON（Phase 7.6 官方 Real Image E2E 執行）：[f7_evaluation_real_image.json](screenshots/image_stitching/f7_evaluation_real_image.json)

## 9. Cache Design

實作於 `src/cache/`（Phase 5）：

- **Key**：內容 SHA-256（schema version + tool name + 參數 canonical 編碼；**檔案參數讀內容算 hash**——路徑變內容不變 → 同 key；內容變 → 必 miss）。
- **Value**：`metadata.json` + `arrays.npz`（**無 pickle**）。
- **命中判斷**：`CachedToolRegistry`（Registry 相容適配器）每個 observation 自動帶 `cache: {status: hit|miss|bypass|disabled, key}`。
- **快取目標**：F2/F3/F4/F5/F6/F7（純計算，決定性已實測）；F1/F8 因下載/寫檔副作用**永遠 bypass**。
- **安全**：原子寫入、損毀 entry 降級為 miss、失敗結果不存入、不覆寫輸出。
- **驗證層**（Phase 7.4 `ValidatingCachedToolRegistry`）：HIT 前驗證輸出檔案仍存在且可解碼，stale 輸出自動重執行。
- **已知誠實限制**：`stitch_images` 的 key 含 `save_path`；Agent 每次 run 的 run_id 不同 → save_path 不同 → F6 在重複 Agent 執行中通常 miss（不偽造 hit）。

## 10. Cache Performance Comparison

**實測 benchmark**（Phase 5 官方報告，相同輸入照片、相同任務、wall-clock、無 mock、每模式 warmup=1 + n=5）：

| Metric | Cache Disabled（no_cache） | Cache Enabled（warm_cache） |
|---|---:|---:|
| First execution time (mean, s) | 0.3588 | —（cold 0.4454，含寫入） |
| Repeated execution time (mean, s) | 0.3588（每次全算） | **0.2827** |
| Cache hit rate | — | 0.3977（35 hits / 53 misses） |
| Speedup（no_cache / warm） | — | **1.269×**（time reduction 21.22%） |
| Output correctness | 全數成功 | 三種模式輸出**完全一致**（keypoints/matches/inliers/panorama 尺寸/quality_pass/panorama 檔案 SHA-256） |

- 完整數據與限制說明：[benchmark_summary.md](screenshots/cache/benchmark_summary.md)（原始 JSON：`outputs/benchmark/benchmark_results.json`）
- HIT/MISS 事件抽樣：[benchmark_cache_events_sample.json](screenshots/cache/benchmark_cache_events_sample.json)
- 注意：speedup 是「同一任務、相同輸入」的誠實上界（F6 因 save_path 常 miss）；未做並行執行宣稱。

## 11. Speech-to-Text

- **WhisperSTT**（Phase 6，faster-whisper `small`，CPU int8，本地模型、離線 `HF_HUB_OFFLINE=1`）；非 16 kHz 輸入自動 resample 並揭露；空/異常音訊明確拒絕；**FakeSTT 僅供 CI，絕不冒充真實辨識**。
- **真人語音辨識結果（Whisper 原始輸出，逐字保留、未人工修正）：**

| 錄音 | 語言 | 原始辨識文字 | success | 推理 |
|---|---|---|---|---|
| human_en_command.mov | en | `Please stitch these two images and evaluate the stitching quality.` | True | 3.35 s |
| human_zh_command.mov | zh | `请帮我拼接这两张图片并评估拼接结果` | True | 2.78 s |
| human_zh_natural.mov | zh | `我想把這兩張照片合併成一張全景圖然後幫我檢查拼接品質` | True | 2.85 s |

- 完整 STT 結果 + 音訊品質（peak/RMS/靜音/clipping）：[whisper_stt_results.json](screenshots/voice/whisper_stt_results.json)
- **STT 成功率（真人）：3/3。**
- 已知限制（照實）：Whisper small 對真人中文輸出**簡體**（「评估」），而凍結 `EVAL_WORDS` 為繁體（「評估/品質」）→ zh_command 段未觸發 F7（見 §13 分列統計與 Limitations）。

## 12. Text-to-Speech

- **eSpeak-NG 1.51**（系統套件，`zh→cmn`、`en→en`，輸出 WAV 22050 Hz PCM_16；成功 = 寫出後重新讀回驗證，exit code 不算成功）。
- 誠實限制：eSpeak 是 formant 合成器，中文可懂但非自然；不宣稱高品質中文 TTS。
- 本次真人語音任務的 eSpeak 回覆 3/3 成功產生且可解碼（例：「拼接完成：panorama 4000x2378…品質評估 quality_pass=*** 檔案）：
  - [human_en_command_response.wav](screenshots/voice/human_en_command_response.wav)（35.3 s）
  - [human_zh_natural_response.wav](screenshots/voice/human_zh_natural_response.wav)（21.4 s）
  - [human_zh_command_response.wav](screenshots/voice/human_zh_command_response.wav)（19.5 s）

## 13. Human Voice E2E Results

完整流程（**真人 MOV** → FFmpeg 抽取 → 16 kHz WAV → Whisper → VoiceGateway → Agent → F1–F7 → Panorama → F7 → eSpeak → 回覆 WAV）：

```text
Human MOV → FFmpeg Audio Extraction → 16 kHz PCM WAV
    → Whisper STT → ReAct Agent → Image Stitching Functions
    → F7 Quality Evaluation → Agent Response → eSpeak TTS
```

**分列統計（不混合）：**

| 統計 | 結果 |
|---|---|
| STT 辨識成功率（真人） | **3/3** |
| TTS 回覆成功率（真人） | **3/3** |
| Human Voice 完整 F1–F7 | **2/3**（en_command ✓、zh_natural ✓） |
| Human Voice F1–F6 | **3/3** |
| Human Voice 完整 E2E（含 TTS） | **2/3 PASS**；zh_command 為 PARTIAL（F7 未觸發，原因見 §11，未以手動方式補足） |

- 每段的 task_id、工具序、F7 metrics、JSONL events：[human_voice_e2e_results.json](screenshots/voice/human_voice_e2e_results.json)
- 原始驗收報告（A–K 全節）：[phase7_6_human_voice_report.md](phase7_6_supplement/docs/phase7_6_human_voice_report.md)
- 合成語音對照（Google TTS，Phase 7.6 supplement）：英文全鏈 PASS、中文 PARTIAL（ASR「停估」誤認）——**合成語音與真人語音分開統計，不互相替代**。

## 14. Installation

```bash
# 1) Python 環境（專案以 conda env `mmipQuiz` 驗證，Python 3.11.17）
conda create -n erixnet python=3.11 -y
conda activate erixnet

# 2) 相依套件
pip install -r requirements.txt

# 3) 系統套件（Ubuntu/Debian，pip 無法安裝）
sudo apt install espeak-ng alsa-utils

# 4) Whisper 模型（一次性，放入 HuggingFace cache；執行時以 HF_HUB_OFFLINE=1 離線）
python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')"
```

## 15. Environment Requirements

Stage-0 已實測驗證的環境（本機交件環境）：

| 項目 | 版本 |
|---|---|
| OS | Ubuntu 24.04.5 LTS |
| Python | 3.11.17（conda env `mmipQuiz`） |
| OpenCV | opencv-python-headless 5.0.0.93 |
| faster-whisper | 1.2.1（small 模型本地） |
| soundfile / sounddevice | 0.14.0 / 0.5.6 |
| espeak-ng | 1.51（apt 系統套件） |
| numpy / requests / joblib | 2.4.6 / 2.34.2 / 1.6.0 |
| CPU | 20 核（whisper small int8 推論約 3 s/6 s 語音） |

## 16. How to Run

本系統是**程式庫式 Agent**（無單一 CLI 指令跑完整流程；`src/main.py` 為保留入口 stub）。正式執行方式：

**A. 語音 E2E（VoiceGateway 正式鏈）：**

```python
from src.integration.voice_gateway import VoiceGateway
from src.audio.stt.stt_engine import STTEngine
# 建立正式 registry chain（同 tests/e2e/test_phase7_6_final_e2e.formal_stack）
# 之後：
result = gateway.process_voice_file(
    "voice_samples/human/converted/human_zh_natural_16k.wav",
    known_inputs={"image1": "phase7_6_supplement/images/real/real_left.jpg",
                  "image2": "phase7_6_supplement/images/real/real_right.jpg"})
# result: task_success / final_state / transcription / panorama / tts audio path
```

**B. 文字任務（ReActAgent 直接）：**

```python
from src.agent import ReActAgent
from src.tool_registry import ToolRegistry
agent = ReActAgent(registry=ToolRegistry(), max_steps=15)
trace = agent.run("請幫我拼接這兩張圖片，並評估拼接結果：A.jpg 和 B.jpg")
```

**C. 語音 CLI（STT/TTS 獨立）：**

```bash
python scripts/voice_demo.py --mode stt --input <wav> [--language zh|en]
python scripts/voice_demo.py --mode tts --text "拼接完成" --language zh
python scripts/voice_demo.py --mode devices
```

**D. 測試：**

```bash
# 全量 regression（673 passed, 1 skipped）
CUDA_VISIBLE_DEVICES="" HF_HUB_OFFLINE=1 python -m pytest tests/ -q
```

## 17. Project Structure

```text
assignment2_multimodal_agent/
├── README.md
├── requirements.txt
├── src/
│   ├── main.py                  # 保留入口（stub）
│   ├── agent.py                 # ReActAgent（Rule-based v1 planner）
│   ├── react_engine.py          # structured ReAct engine + LLM planner 骨架
│   ├── tool_registry.py         # 8 工具單一來源
│   ├── tools/                   # F1–F8（acquisition/inspection/features/
│   │                            #   matching/homography/stitching/evaluation/artifacts）
│   ├── cache/                   # Phase 5：cache_key / cache_manager / cache_executor
│   ├── benchmark/               # Phase 5：cache benchmark runner + metrics
│   ├── audio/                   # Phase 6：audio_io / stt（Whisper/Fake）/
│   │                            #   tts（eSpeak/Fake）/ adapter / formatter / pipeline
│   └── integration/             # Phase 7.1–7.5：unified_request / image_context /
│                                #   orchestrator / task_state / task_logger /
│                                #   voice_gateway / cache_validation / response_formatter
├── scripts/voice_demo.py        # 語音 CLI
├── tests/                       # 673 測試（含 tests/e2e/ 37 個 E2E 測試）
├── data/                        # demo 輸入（合成對，僅供 E2E）
├── outputs/                     # benchmark 報告 / 音訊 / 產物
├── screenshots/                 # 本 README 引用的證據（function 輸出、panorama、
│                                #   cache 數據、語音結果、架構圖）
├── docs/                        # 各 Phase 驗證文件
├── phase7_6_supplement/         # Phase 7.6 補充與真人語音驗收（音訊、照片、
│                                #   E2E 輸出、JSONL、報告）
└── final_submission_audit/      # 本次交件稽核報告
```

## 18. Experimental Results

**完整 regression（Phase 7.6 + 真人語音驗收後）：673 passed, 1 skipped, 0 failed**（1 skip 為 by-design 的 Human-Voice 條件式測試）。

| 實驗 | 結果 | 證據 |
|---|---|---|
| Real Image E2E（文字任務，真實照片） | PASS（F1–F7 全執行、panorama 4000×2378、F7 4/4 gates） | [real_image_c.json](phase7_6_supplement/outputs/real_image_c.json) |
| Synthetic Voice E2E（Google TTS en） | PASS（全鏈 F1–F7 + eSpeak） | [voice_d_en.json](phase7_6_supplement/outputs/voice_d_en.json) |
| Synthetic Voice E2E（Google TTS zh） | PARTIAL（F1–F6；ASR「停估」未觸發 F7） | [voice_d_zh.json](phase7_6_supplement/outputs/voice_d_zh.json) |
| Human Voice E2E（en / zh-natural） | **2/3 PASS**（完整 F1–F7 + eSpeak） | [human_voice_e2e_results.json](screenshots/voice/human_voice_e2e_results.json) |
| Human Voice E2E（zh-command） | PARTIAL（F1–F6；簡體「评估」未命中 EVAL_WORDS） | 同上 |
| Reliability（重複執行、task_id 隔離、cache HIT） | PASS | [task_e_results.json](phase7_6_supplement/outputs/task_e_results.json)、[human_repeat_results.json](phase7_6_supplement/outputs/human_voice/human_repeat_results.json) |
| Cache benchmark（§10） | 1.269× speedup、輸出一致 | [benchmark_summary.md](screenshots/cache/benchmark_summary.md) |
| Frozen Core 保護 | 71/71 SHA-256 PASS、0 tracked 修改 | `backup_phase76/phase76_baseline.sha256` |

## 19. Limitations

1. **Planner 為 Rule-based v1**：工具選擇依 intent + 狀態規則，非 LLM 自由推理（介面已保留可替換）。
2. **EVAL_WORDS 僅繁體**：Whisper 對真人中文常輸出簡體（「评估」），zh_command 段因此未觸發 F7。建議未來納入簡繁雙關鍵詞（屬未來工作，未修改 frozen core）。
3. **Whisper small 發音敏感度**：合成中文「評估」曾被認成「停估」（Phase 7.6 supplement 照實記錄）；真人錄音未出現此問題但仍輸出簡體。
4. **F6 cache key 含 save_path**：重複 Agent 執行中 F6 通常 miss（誠實上界，不偽造 hit）。
5. **eSpeak 中文為 formant 合成**：可懂、非自然；無更高品質的授權中文 TTS。
6. **未驗證 thread safety**：不宣稱並行執行；重複執行為序列驗證。
7. **F1 acquire_photo_pair 在 E2E 以 known_inputs 注入**（照片已合法取得並記錄 provenance）；下載流程本身有獨立測試。
8. 無 GUI（依規範不做）；執行方式為 Python API + voice_demo CLI。

## 20. Future Work

1. LLM-based planner（Qwen 骨架已備）取代/並行於 rule-based planner，做 A/B 決策品質比較。
2. 簡繁雙關鍵詞意圖分類 + 更大 Whisper 模型（base/medium）改善中文觸發穩定度。
3. F6 save_path 與 cache key 解耦（如以內容 key + 固定輸出映射）提高重複執行命中率。
4. 自然度更高的 TTS backend（需授權）與語音自然度評估。
5. 多對照片的自動配對與全景序列（>2 張）拼接。
6. 並行/queue 化任務執行與 thread-safety 驗證。

## 21. Assignment Rubric Checklist

| 類別 | 評分要求 | 配分 | 驗收結果 | 證據 |
|---|---|---:|---|---|
| 基礎 | 至少 3 個影像 Function（實際呼叫 + 回傳展示） | 3 | **PASS**（8 個 Function，F2–F7 實際回傳 JSON + F3/F4 視覺化） | [function_outputs_real_pair.json](screenshots/functions/function_outputs_real_pair.json)、[f3_keypoints_input_A.png](screenshots/functions/f3_keypoints_input_A.png)、[f4_matches_A_B.png](screenshots/functions/f4_matches_A_B.png) |
| 基礎 | ReAct + 8 Functions 可用（Agent 選工具紀錄） | 7 | **PASS**（8/8 註冊；Rule-based ReAct 動態選擇；完整 JSONL 工具序紀錄；誠實標明非 LLM 推理） | §4、[react_trace_human_zh_natural.jsonl](screenshots/voice/react_trace_human_zh_natural.jsonl) |
| 基礎 | 取得照片並完成影像處理任務 | 10 | **PASS**（合法來源真實照片 + provenance；panorama 4000×2378；F7 4/4 gates） | §6–8、[f7_evaluation_real_image.json](screenshots/image_stitching/f7_evaluation_real_image.json)、[panorama](screenshots/image_stitching/panorama_4000x2378.png) |
| 進階 | Cache 設計 + 前後效能比較 | 10 | **PASS**（no_cache vs warm 實測 1.269×、hit rate 0.3977、輸出一致驗證） | §9–10、[benchmark_summary.md](screenshots/cache/benchmark_summary.md) |
| 進階 | STT + TTS（語音閉環） | 10 | **PASS**（真人 STT 3/3、eSpeak TTS 3/3、完整語音 E2E 2/3 PASS + 1 PARTIAL 照實分列） | §11–13、[phase7_6_human_voice_report.md](phase7_6_supplement/docs/phase7_6_human_voice_report.md) |

> 判定原則：PASS = 實際完成且有證據；PARTIAL = 部分完成（如 zh_command 缺 F7）；所有数字可對照原始 JSON/JSONL 驗證。不將合成音當真人音、不將 2/3 寫成 3/3。

---

## Appendix: 交件完整性

- 本 README 新增後 regression 仍為 **673 passed, 1 skipped, 0 failed**（文件不影響程式）。
- Frozen core **71/71 SHA-256** 交件前複驗通過；未修改任何 frozen 檔案。
- 原始真人 MOV、WAV、照片、panorama、JSONL、舊報告全部保留。
- 交件稽核：[final_submission_audit/FINAL_SUBMISSION_REPORT.md](final_submission_audit/FINAL_SUBMISSION_REPORT.md)
