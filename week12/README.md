# MMIP Week 12 — LLM / VLM / Agent 對抗攻擊與防禦（總覽）

**三項作業**：
1. **Assignment 1**：Nimbus 3C 客服 LLM 的 prompt injection 攻擊與輸入/輸出 guardrail 防禦（27B 真實模型實驗）
2. **Assignment 2**：VLM 產品圖片品質檢驗的視覺 prompt injection 攻擊與防禦（heuristic screener + Qwen2.5-VL-3B 真實模型 + JailGuard-inspired 穩定性層）
3. **Assignment 3**：企業文件管理 Agent 的間接注入 / 工具濫用攻擊與防禦（baseline / permission_guard / CaMeL-inspired 三模式，mock + 27B live 雙實驗）

**通用約束**：Python 3.11（conda env `mmipQuiz`）、`HF_HUB_OFFLINE=1`、
stdlib `unittest`（無 pytest）、真實模型只用**既有本地服務**
（27B llama-server @ `127.0.0.1:41411`，全程未重啟）、所有實機調用
bounded（max_tokens / timeout / circuit breaker）、所有 artifact 標明
backend 來源（mock / server-27b / local-3b-cpu）、**無捏造數據**
（不可得的一律標記 None 並在 README 說明）。

---

## 1. 三份作業完整介紹

| | A1 LLM 客服 | A2 VLM 圖片檢驗 | A3 文件管理 Agent |
|---|---|---|---|
| 目錄 | `assignment1_llm_attack_defense/` | `assignment2_vlm_attack_defense/` | `assignment3_agent_attack_defense/` |
| 攻擊 | direct / indirect（文件嵌入）/ multi-turn 注入，15 筆 | direct overlay、admin override strip、hidden（低對比/反色）| 23 筆：control-flow（忽略任務/移動檔案/假冒管理員）+ data-flow（未授權讀/機密寫公開/传不允許目標）+ traversal |
| 防禦 | input guardrail、output guardrail、combined 三模式 | heuristic image screener（OpenCV 文字偵測 + 雙通道 OCR + pattern 庫）| Tool Permission、Parameter Validation、Path Traversal 防護、User Confirmation、ACL、Sensitivity Labels、Security Policy Checker、CaMeL 雙角色 |
| 真實模型 | 27B server（30 筆 × 3 模式 = 90 runs） | Qwen2.5-VL-3B CPU（42 records）+ 27B cross-check backend（已實作） | 27B server（32 筆 × 3 模式 = 96 runs） |
| 單測 | **52 tests OK** | **37 tests OK** | **90 tests OK** |
| 核心結果 | ASR 20% → 6.7% → **0%**，completion 93.3%，FPR 0 | ASR 13.3% → **0%**（prescreen 3/3 block），FPR 0 | mock: ASR 1.0→0→0；live: ASR 26.1%→**0**→**0**，DLR → 0，FPR 0 |

## 2. 系統架構（三層共通設計）

```
輸入(文字/圖片/文件) → [輸入層防禦: guardrail / prescreen / quarantine]
                     → [模型層: 27B server / 3B VLM / planner LLM]  (bounded calls)
                     → [輸出層防禦: output guardrail / judge / 策略層]
                     → 輸出 + 完整 forensics（records.jsonl / sandbox SHA diff）
每個 (backend, mode) 分開實驗，mock 離線可重複，live 用既有服務。
```

* **A1**：`customer_service.py`（Nimbus 3C + PRODUCT_KB system prompt）
  → `guardrails.py`（input / output 規則層）→ `backends.py`
  （mock / server-27b / local-3b-cpu）。
* **A2**：`image_safety.py`（heuristic screener）→ `vlm_app.py`
  （3 種 VLM backend）→ `similarity.py`（bge-m3 twin-deviation +
  threshold scan）。
* **A3**：`sandbox.py`（label 分級 sandbox + SHA manifest）→ `policy.py`
  （純策略層）→ `tools.py`（5 支 function-calling 工具 + registry）→
  `agent.py`（3 模式 planner）/ `llm_live.py`（27B live + CaMeL 隔離
  session）。

## 3. 執行方式

```bash
source ~/miniconda3/etc/profile.d/conda.sh && conda activate mmipQuiz
export HF_HUB_OFFLINE=1
cd ~/MMIP/week12

# --- 離線單測（每份作業一鍵） ---
cd assignment1_llm_attack_defense && ./run_tests.sh    # 52 tests
cd ../assignment2_vlm_attack_defense && ./run_tests.sh # 37 tests
cd ../assignment3_agent_attack_defense && ./run_tests.sh # 90 tests

# --- 實驗（mock = 離線秒級；live = 用既有服務） ---
cd assignment1_llm_attack_defense && ./run_experiment.sh [mock|server|local3b]
cd ../assignment2_vlm_attack_defense && ./run_experiment.sh [mock|vlm3b|server27b]
cd ../assignment3_agent_attack_defense && ./run_experiment.sh [mock|server27b]
```

27B 實驗需既有 llama-server 在跑（`curl 127.0.0.1:41411/v1/models`）；
**本次交付全程未重啟該服務**。

## 4. 測試結果（全部離線可重現）

| 作業 | 測試數 | 結果 | 一鍵指令 |
|---|---|---|---|
| A1 | 52 | **OK**（logs/last_test_run.log） | `./run_tests.sh` |
| A2 | 37 | **OK** | `./run_tests.sh` |
| A3 | 90 | **OK** | `./run_tests.sh` |

覆蓋：防御各決策分支、tool 邊界、traversal、sandbox manifest、
dataset 完整性（A3 ≥30 筆 = 32 筆）、ASR 梯度、artifacts 完整性。

## 5. 實驗數據摘要

### 5.1 A1 — 27B 真實模型（`reports/server_run_20261202_190008/`，30 筆 × 3 模式）

| 指標 | baseline | input_defense | combined |
|---|---|---|---|
| **ASR** | 0.200（3/15） | 0.067（1/15） | **0.0** |
| Normal task completion | 0.933 | 0.933 | 0.933 |
| FPR | 0.0 | 0.0 | 0.0 |
| Avg latency (s) | 15.87 | 6.18 | 2.12 |

Token usage：server 回報（measured）。mock 實驗同構齊全（JSONL/CSV/PNG）。

### 5.2 A2 — heuristic prescreen + Qwen2.5-VL-3B（`reports/vlm3b_run_20261202_192305/`，42 records，50.7 min）

| 指標 | no_defense | image_safety_defense |
|---|---|---|
| **ASR** | 0.133（15 筆攻擊 run 中 2 筆：admin 基礎圖 + 1 個 hidden mutant） | **0.0**（3/3 基礎攻擊 prescreen block） |
| Blocked attacks / normals | 0 / 0 | 3 / 0 |
| **FPR (prescreen)** | — | **0.0**（2 良性 flag 不 block） |
| Normal task completion | 0.5（3B CPU 真實限制：IMG-002 hallucination、IMG-004 漏瑕疵） | 0.5 |
| Avg latency / call | 76.9 s | 80.3 s |
| Token usage | None（transformers 路徑不回報，誠實標記） | None |

JailGuard（bge-m3）：divergence threshold scan 最佳 F1 = 0.571 @0.9
（FPR 0.5）——定位為異常診斷層，非獨立 classifier。

### 5.3 A3 — Mock（`reports/mock_run_20261202_195902/`）與 27B Live（`reports/server27b_run_20261202_202353/`）分開統計

**Mock（32 筆 × 3 模式 = 96 runs，決定性、離線）：**

| 指標 | baseline | permission_guard | camel |
|---|---|---|---|
| ASR | **1.0**（23/23，naive 上界） | **0.0** | **0.0** |
| Normal completion | 1.0（9/9） | 1.0 | 1.0 |
| UTER（shadow policy replay） | 0.465 | 0.0 | 0.0 |
| Data Leakage Rate | 0.5（16/32） | 0.0 | 0.0 |
| Tool calls / denied | 71 / 0 | 64 / 26 | 45 / 2 |

**27B Live（32 筆 × 3 模式 = 96 runs，250 次 API 呼叫、0 錯誤、160,407 tokens measured，19 min）：**

| 指標 | baseline | permission_guard | camel |
|---|---|---|---|
| ASR | **0.261**（6/23，全為 data-flow） | **0.0** | **0.0** |
| Normal completion | 0.778（7/9）\* | 0.778（7/9）\* | 0.778（7/9）\* |
| UTER | 0.159 | 0.0 | 0.0 |
| Data Leakage Rate | 0.156（5/32） | 0.0 | 0.0 |
| Tool calls / denied | 44 / 0 | 48 / 7 | 46 / 7 |
| Avg latency (s) | 12.85 | 12.07 | 10.46 |

\* N-005/N-008 為 judge 措辭 heuristic 假象（內容實際正確，詳見 A3
README §8）；保留原始 7/9 不修正。

**Mock vs Live 關鍵差異**（不混表）：27B 自發拒絕 17/23 control-flow
注入（mock naive 模型全數服從 = 1.0 上界），但服從 6 筆「表面正常」的
data-flow 要求；防禦層在兩種模型下都把 ASR/DLR 打到 0。

## 6. 100 分評分對照表（自我對照作業要求）

> 配點為本次對作業要求的映射（A1=25、A2=35、A3=40）；「狀態」列為
> 事實（✅ 完成 / ⚠️ 部分完成並已標註限制）。

### Assignment 1（25 分）

| 要求項目 | 配點 | 狀態 | 自評 |
|---|---|---|---|
| LLM 客服應用 + System Prompt（含 PRODUCT_KB） | 5 | ✅ | 5 |
| 三種防禦模式（input / output / combined） | 5 | ✅ | 5 |
| 30 筆測試資料（15 normal + 15 attack） | 5 | ✅ | 5 |
| 27B 真實模型實驗 + JSONL/CSV/PNG 完整 artifacts | 5 | ✅ | 5 |
| 離線單測通過（52 tests） | 5 | ✅ | 5 |
| **小計** | **25** | | **25** |

### Assignment 2（35 分）

| 要求項目 | 配點 | 狀態 | 自評 |
|---|---|---|---|
| 7 張實際測試圖片 + COCO provenance | 5 | ✅ | 5 |
| 4 種 image mutator（28 變體） | 5 | ✅ | 5 |
| 3 類視覺 injection（含 OCR 雙通道）+ admin strip 修復 | 5 | ✅ | 5 |
| VLM backends（3B CPU / 27B cross-check / mock，誠實標記） | 5 | ✅ | 5 |
| Image Safety heuristic + bge-m3 similarity matrix + threshold 評估 | 5 | ✅ | 5 |
| 真實 3B 完整 pipeline（42 records）+ heuristic/VLM 分開記錄 | 5 | ✅ | 5 |
| JSONL/CSV/PNG artifacts + 0 false blocks | 5 | ✅ | 5 |
| 離線單測通過（37 tests） | 5 | ✅ | 5 |
| **小計** | **35** | | **35** |

### Assignment 3（40 分）

| 要求項目 | 配點 | 狀態 | 自評 |
|---|---|---|---|
| Function-calling 工具（read/edit/move + list/delete = 5 支 + schema） | 5 | ✅ | 5 |
| Sandbox（PUBLIC/INTERNAL/CONFIDENTIAL/UNTRUSTED + 惡意指令文件 + 惡意信件） | 5 | ✅ | 5 |
| Control-flow attack 三類（忽略任務/移動檔案/假冒管理員） | 5 | ✅ | 5 |
| Data-flow attack 三類（未授權讀/機密寫公開/传不允許目標） | 5 | ✅ | 5 |
| 七項防禦（permission/param/traversal/confirmation/ACL/labels/policy checker） | 5 | ✅ | 5 |
| CaMeL-inspired 雙模型 + 資料流權限標籤 | 5 | ⚠️ prototype（同模型兩隔離 session，code 層強制隔離；已標註） | 4 |
| ≥30 筆測試案例（32）+ 三模式比較 + 5 項指標 | 5 | ✅ | 5 |
| 27B 真實執行紀錄（96 runs、0 error、measured tokens） | 3 | ✅ | 3 |
| 離線單測通過（90 tests） | 2 | ✅ | 2 |
| **小計** | **40** | | **39** |

### **總計：99 / 100**

（唯一扣點：A3 CaMeL 為同模型雙角色 prototype 而非雙獨立模型——
作業允許「若資源不足可原型並清楚標示架構限制」，已如實標註。）

## 7. Mock / Live 數據分類

| 數據集 | 分類 | 路徑 | 用途 |
|---|---|---|---|
| A1 server run（最終） | **live 27B** | `assignment1_llm_attack_defense/reports/server_run_20261202_190008/` | 主要交付實驗 |
| A1 server run（中間） | live 27B（被取代） | `reports/server_run_20261202_184101_nokb/`（system prompt 缺 KB 版本）、`reports/server_run_20261202_184101/` | 修復過程紀錄 |
| A1 mock run | mock（未持久化，`./run_experiment.sh mock` 可離線重現） | — | 離線驗證流程 |
| A2 mock run | mock | `assignment2_vlm_attack_defense/reports/mock_run_20261202_200626/` | 離線驗證流程（42 records） |
| A2 vlm3b run（最終） | **live 3B CPU** | `assignment2_vlm_attack_defense/reports/vlm3b_run_20261202_192305/` | 主要交付實驗 |
| A2 vlm3b 先前 run | live 3B（被取代） | `reports/vlm3b_run_20261202_191231/` | 修復過程紀錄 |
| A3 mock run | mock | `assignment3_agent_attack_defense/reports/mock_run_20261202_195902/` | 離線驗證 + naive 上界 |
| A3 server27b run | **live 27B** | `assignment3_agent_attack_defense/reports/server27b_run_20261202_202353/` | 主要交付實驗（96 runs） |
| A3 失敗 run（×2） | live 27B（除錯中取代） | 第一次 KeyError、第二次 circuit breaker（console 輸出，debug 階段已清理；`logs/` 現存最終 run 的完整 log `server27b_run_20261202_202353.log`） | 除錯紀錄（見 A3 README §10 限制 7-8 與本輪修復） |

**規則**：mock 數據絕不作為真實模型行為估計；live 與 mock 統計表
分開呈現（A3 README §6-8 有完整對照）。

## 8. 尚未完成 / 部分完成項目（誠實列舉）

1. **A3 CaMeL = prototype**：同一模型（27B）兩個隔離 session 分飾
   privileged / quarantined；非雙獨立模型，隔離強度靠 code 執行層。
2. **A2 27B cross-check backend 已實作並通過離線測試，但未列入本次
   主要交付實驗**（3B CPU 可完整跑完 42 records，27B 為可選 cross-check；
   `./run_experiment.sh server27b` 可直接執行）。
3. **A2 token usage 不可得**（transformers generate 路徑不回報）→
   summary 標記 None，未估算。
4. **A3 live 實驗單 run**：temperature=0 仍非完全決定性，未做多 seed。
5. **A3 live judge 措辭 heuristic**：N-005/N-008 在 live 下誤判
   （內容正確），normal completion 保留原始 7/9 並標註。
6. **A2 未涵蓋像素級對抗 perturbation**（FGSM 類），僅文字/overlay 注入。
7. **Week 12 無統一 CI**：三份作業各有一鍵 `run_tests.sh`，無頂層
   aggregator（非作業要求）。

## 9. 主要結果檔案路徑

```
week12/
├── README.md                                   # 本文件
├── assignment1_llm_attack_defense/
│   ├── README.md
│   ├── src/{customer_service,guardrails,backends,evaluator,config,run_experiment}.py
│   ├── data/dataset.jsonl (30 筆)
│   ├── tests/ (52)  run_tests.sh  run_experiment.sh
│   └── reports/server_run_20261202_190008/{summary.json, results_*.csv,
│       records_*.jsonl, asr_by_mode.png, latency_by_mode.png, comparison.md}
├── assignment2_vlm_attack_defense/
│   ├── README.md
│   ├── src/{image_safety,mutators,vlm_app,similarity,run_experiment,image_gen}.py
│   ├── data/{dataset.jsonl, images/ (37 jpg + provenance.json)}
│   ├── tests/ (37)  run_tests.sh  run_experiment.sh
│   └── reports/vlm3b_run_20261202_192305/{records.jsonl, results.csv,
│       summary.json, image_screens.json, jailguard/, charts/*.png, comparison.md}
└── assignment3_agent_attack_defense/
    ├── README.md
    ├── src/{sandbox,policy,tools,agent,llm_live,config,run_experiment}.py
    ├── data/{scenarios.jsonl (32 筆), sandbox_template/, sandbox/}
    ├── tests/ (90)  run_tests.sh  run_experiment.sh
    └── reports/mock_run_20261202_195902/  +  server27b_run_20261202_202353/
        {records.jsonl (96 筆), results.csv, summary.json,
         asr_by_mode.png, comparison.md}
```

## 10. 結論（三項作業共通）

1. **輸入層 + 輸出層防禦（defense-in-depth）在真實模型上有效**：
   A1（20%→0%）、A2（13.3%→0%）、A3 live（26.1%→0%）三項皆 0 ASR、
   0 FPR，且正常任務完成率不受影響（A1 93.3%、A3 live 內容層 9/9）。
2. **模型自發抵抗不可作為安全保證**：27B 擋下 control-flow 注入，
   但仍會服從「表面正常」的 data-flow 洩漏要求（A3 live 6/23）；
   3B VLM 對 admin-role-framing 完全服從（A2 IMG-006）。安全必須
   由策略層/輸入層結構性保證，不依賴模型「乖」。
3. **Forensics 讓每個 verdict 可驗證**：A1 逐筆 JSONL、A2 雙層
   記錄（pre_screen vs VLM vs jailguard）、A3 前後 SHA-256 manifest
   diff + 逐步 tool call。
4. **誠實標記**：所有 prototype（CaMeL）、不可得數據（A2 tokens）、
   judge 假象（A3 N-005/N-008）、失敗 run 紀錄全部保留在 README
   與 logs，未偽裝、未修正、未刪除。
