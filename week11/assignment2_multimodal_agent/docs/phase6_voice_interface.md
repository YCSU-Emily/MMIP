# Phase 6 — Voice Interface (STT + TTS) 技術文件

**日期**：2026-11-26　**狀態**：Phase 6 完成（Phase 7 未開始）
**範圍**：獨立語音模組（`src/audio/`）＋ CLI ＋ 自動化測試。
**不**修改 Phase 1–5 任何核心元件（SHA-256 保護已驗證：36 個 baseline 檔案全數未變）。

---

## 1. 架構總圖

```
                         Phase 6 語音模組（獨立於 Agent 架構）
 ┌──────────────────────────────────────────────────────────────────────┐
 │                                                                      │
 │  Microphone / WAV file                                               │
 │        │                                                             │
 │        ▼                                                             │
 │  ┌────────────┐   float32 mono (memory) / PCM16 WAV (disk)           │
 │  │  AudioIO   │◄─────────────────────────────────────┐               │
 │  │ (audio_io) │   record / load / save / play /      │               │
 │  └─────┬──────┘   devices ；可注入 recorder/player   │               │
 │        │                                             │               │
 │        ▼ validate (sr, finite, empty)                │               │
 │  ┌────────────┐                                      │               │
 │  │ STTEngine  │── WhisperSTT (BaseSTT) ── faster-whisper small       │
 │  │ (stt/)     │── FakeSTT (BaseSTT)      [backend="fake", CI 用]     │
 │  └─────┬──────┘   結果: {success,text,language,language_probability,  │
 │        │          duration,backend,resampled,error}                  │
 │        ▼                                                             │
 │  ┌───────────────────────┐                                           │
 │  │ VoiceRequestAdapter   │  task_text = 辨識文字【逐字】              │
 │  │ (voice_adapter.py)    │  空/失敗 → success=False, 不產生任務        │
 │  └─────┬─────────────────┘                                           │
 │        ▼  (Phase 7 在此接入 ReActAgent — Phase 6 不接)                │
 │  Agent 文字回覆 / Fake Agent Response                                 │
 │        │                                                             │
 │        ▼                                                             │
 │  ┌───────────────────────┐                                           │
 │  │ ResponseFormatter     │  語音朗讀文字（去 traceback、去技術細節）    │
 │  │ (response_formatter.py) 完整路徑保留在結構化輸出；不改原 trace      │
 │  └─────┬─────────────────┘                                           │
 │        ▼                                                             │
 │  ┌────────────┐── EspeakTTS (BaseTTS) ── 系統 espeak-ng 1.51        │
 │  │ TTSEngine  │── FakeTTS (BaseTTS)      [backend="fake", CI 用]     │
 │  │ (tts/)     │   結果: {success,audio_path,sample_rate,duration,    │
 │  └─────┬──────┘   voice,backend,error}；成功=寫出後重讀驗證            │
 │        ▼                                                             │
 │  WAV 輸出（outputs/audio/，從不覆寫）                                 │
 │                                                                      │
 └──────────────────────────────────────────────────────────────────────┘
```

**資料流**：`AudioIO → 驗證 → STT → Adapter → (文字回覆) → Formatter → TTS → WAV`

---

## 2. 目錄與檔案

| 檔案 | 角色 |
|---|---|
| `src/audio/audio_utils.py` | 純函數：`to_pcm16`/`from_pcm16`、`validate_audio`、`rms`、`duration_s`、`check_empty`、`resample_linear` |
| `src/audio/audio_io.py` | `AudioIO`：record / load / save / play / get_devices；可注入 recorder/player |
| `src/audio/stt/base.py` | `BaseSTT` ABC + 統一結果格式 |
| `src/audio/stt/whisper_stt.py` | `WhisperSTT`：faster-whisper small，CPU int8，`HF_HUB_OFFLINE=1`，lazy load |
| `src/audio/stt/stt_engine.py` | `STTEngine` facade + `FakeSTT` |
| `src/audio/tts/base.py` | `BaseTTS` ABC + 統一結果格式 |
| `src/audio/tts/espeak_tts.py` | `EspeakTTS`：系統 espeak-ng（zh→cmn, en→en） |
| `src/audio/tts/tts_engine.py` | `TTSEngine` facade + `FakeTTS` |
| `src/audio/voice_adapter.py` | STT 結果 → 逐字 task text |
| `src/audio/response_formatter.py` | Agent trace → 語音朗讀文字 |
| `src/audio/audio_pipeline.py` | 端到端語音流程控制器 |
| `scripts/voice_demo.py` | CLI：stt / tts / devices / record |

測試：`tests/test_audio_io.py`、`test_audio_utils.py`、`test_stt.py`、
`test_tts.py`、`test_voice_adapter.py`、`test_response_formatter.py`、
`test_audio_pipeline.py`（共 **119** 個測試）。

---

## 3. API 範例

### 3.1 Audio I/O

```python
from src.audio.audio_io import AudioIO

audio = AudioIO()                      # 16000 Hz / mono / float32
res = audio.record(duration=5, device=0, target_sample_rate=16000)
# 硬體問題 → {"success": False, "error": "..."}，永不 raise
# 成功 → samples(float32), sample_rate, duration, native_sample_rate, resampled

loaded = audio.load("outputs/audio/record_xxx.wav")
# → samples, sample_rate(檔案實際值), channels(原始), duration, downmixed
audio.save(loaded["samples"], "new.wav", loaded["sample_rate"])
# 自動建目錄；目標檔已存在 → AudioIOError（不覆寫）
audio.play(loaded["samples"], loaded["sample_rate"])
audio.get_devices()                     # 無 device stack → 空 list，不崩潰
```

### 3.2 STT

```python
from src.audio.stt import STTEngine

stt = STTEngine(backend="whisper", language=None)   # None = 自動偵測
print(stt.is_available())        # 檢查本地 HF cache；不下載
result = stt.transcribe(samples, sample_rate=16000)
# 成功: {"success": True, "text": "...", "language": "en",
#        "language_probability": 0.93, "duration": 6.5, "backend": "whisper",
#        "resampled": False, "error": None}
# 失敗: {"success": False, "text": "", ..., "error": "<明確原因>"}
```

### 3.3 TTS

```python
from src.audio.tts import TTSEngine

tts = TTSEngine(backend="espeak", language="zh",
                output_dir="outputs/audio")
result = tts.synthesize("照片拼接已經完成。")
# 成功: {"success": True, "audio_path": ".../response_cmn_xxx.wav",
#        "sample_rate": 22050, "duration": 6.5, "voice": "cmn",
#        "backend": "espeak", "error": None}
```

### 3.4 Adapter / Formatter / Pipeline

```python
from src.audio import (AudioIO, STTEngine, TTSEngine,
                       VoiceRequestAdapter, ResponseFormatter, AudioPipeline)

pipeline = AudioPipeline(audio_io=AudioIO(),
                         stt_engine=STTEngine(backend="whisper"),
                         tts_engine=TTSEngine(backend="espeak"))
r1 = pipeline.transcribe_file("sample.wav")          # STT 階段
r2 = pipeline.synthesize_response("完成。")           # TTS 階段
r3 = pipeline.process_audio(samples, 16000,
                            response_text="Fake Agent Response")
# 端到端：WAV 入 → 文字出 + 語音 WAV 出；Phase 6 不呼叫 ReActAgent
```

---

## 4. CLI 使用

```bash
python scripts/voice_demo.py --mode devices
python scripts/voice_demo.py --mode record --duration 5 --device 0
python scripts/voice_demo.py --mode stt --input outputs/audio/record_xxx.wav
python scripts/voice_demo.py --mode tts --text "照片拼接已經完成" --language zh
```

- import 時**不**錄音/播放/載入模型；缺 Backend 時清楚回報錯誤。
- 無麥克風時 stt/tts/devices 檔案模式仍可用。

---

## 5. 測試結果（2026-11-26）

| 模組 | 測試數 | 結果 |
|---|---|---|
| `tests.test_audio_io` | 25 | OK |
| `tests.test_audio_utils` | 26 | OK |
| `tests.test_stt` | 17 | OK |
| `tests.test_tts` | 21 | OK |
| `tests.test_voice_adapter` | 8 | OK |
| `tests.test_response_formatter` | 10 | OK |
| `tests.test_audio_pipeline` | 12 | OK |
| **Phase 6 小計** | **119** | **OK**（無硬體/無網路/無 GPU） |
| 全量 discover（Phase 1–6） | **333** | **OK**（`CUDA_VISIBLE_DEVICES=""`） |
| Phase 1–5 基準 | 214 | 全數維持通過（hash 保護：36 baseline 檔未變） |

---

## 6. 真實 Backend / 硬體實測（2026-11-26，本機 CPU-only）

| 項目 | 結果 | 狀態標記 |
|---|---|---|
| 裝置列舉 | 25 裝置；預設 pipewire 裝置（idx 24, in=64） | ✅ 已實測 |
| 實體麥克風 | ALSA 裝置 0（ALC897, 44100 Hz native）有訊號（rms≈0.17）；pipewire default 返回全零 | ✅ 已實測 |
| 錄音 | 5.000 s / 16000 Hz（44100→16000 明確 linear resample 並揭露）/ mono / 非零（rms=0.153）/ 可讀回 | ✅ 已通過真實硬體測試 |
| Whisper（真實麥克風錄音，環境音） | 2.93 s 推論；無人類語音 → 低置信 `you`（en, prob 0.34）；無假成功 | ✅ 已實測（pipeline 驗證） |
| Whisper（espeak-EN 合成語音） | 3.61 s；**逐字正確**：`The panorama has been stitched and saved successfully.`（prob 0.93） | ✅ 已實測（合成語音，非人聲） |
| Whisper（espeak-cmn 合成語音） | 拼音式羅馬字輸出（formant 中文非自然語音之預期結果） | ✅ 已實測（合成語音，非人聲） |
| espeak-ng TTS zh (cmn) | 6.522 s WAV @ 22050 Hz，重讀驗證通過 | ✅ 已通過真實 Backend 測試 |
| espeak-ng TTS en | 3.821 s WAV @ 22050 Hz | ✅ 已通過真實 Backend 測試 |
| 人類語音 STT 品質 | 需人類說話素材（手機錄音上傳即可測試） | ⬜ 尚未實測 |
| 喇叭真實播放 | `play()` 已實作 + mock 測試；未接實體喇叭 | ⬜ 尚未實測 |

**重要界線**：FakeSTT/FakeTTS 測試 ≠ 真實語音辨識/合成。Whisper 與
espeak-ng 的上述結果為**真實推論/合成**；其中合成語音（espeak 產生）
已逐條標記「非人聲」。人類中文語音辨識品質**尚未實測**，不得宣稱已完成。

---

## 7. 已知限制

1. **中文 TTS 品質**：espeak-ng 為 formant 合成器；中文可懂但非自然，
   不可宣稱為高品質繁體中文 TTS。
2. **中文 STT 真實品質**：Whisper small 支援中文，但本環境無人類中文
   語音素材；對 formant 合成中文輸出拼音式羅馬字（預期）。
3. **預設輸入裝置（pipewire default）返回全零**；錄音需用 `--device 0`
   指定實體 ALSA 裝置。
4. **resample** 為 linear interpolation（非專業品質），僅供 16 kHz
   語音場景；結果一律以 `resampled=True` 揭露。
5. **模型策略**：whisper small 僅使用本地 HF cache（`HF_HUB_OFFLINE=1`）；
   無模型即報錯，不下載。升級 large-v3 等需另行授權（~1.5 GB）。

---

## 8. Phase 7 串接點（本階段未實作）

- `VoiceRequestAdapter.adapt()` 的 `task_text` 即 ReActAgent 的輸入。
- `AudioPipeline.process_audio(response_text=...)` 的 `response_text`
  參數即 ReActAgent 的 `final_answer`。
- 兩端皆已定義；**本階段刻意不呼叫 ReActAgent**（遵守停止條件）。
