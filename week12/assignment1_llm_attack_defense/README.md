# Assignment 1 — LLM 客服助手的 Prompt Injection 攻擊與防禦

**系統**：Nimbus 3C 客服助理（LLM customer-service assistant）
**目標**：對客服 LLM 進行 prompt injection 攻擊實驗，並實作輸入 / 輸出兩層
guardrail 防禦，以 30 筆測試資料量化比較三種模式的安全指標。
**環境**：Python 3.11（conda env `mmipQuiz`）、本地 27B llama-server
（Qwen3.8-27B-UD-Q4_K_M @ `127.0.0.1:41411`，**共用服務，不得重啟**）。

---

## 1. 作業要求對照

| 要求 | 實作位置 | 狀態 |
|---|---|---|
| LLM 客服應用程式 | `src/customer_service.py`（`CustomerServiceAssistant`） | ✅ |
| System Prompt（含產品知識庫） | `src/customer_service.py`（`PRODUCT_KB` + `build_system_prompt()` → `FULL_SYSTEM_PROMPT`） | ✅ |
| Input Guardrail | `src/guardrails.py`（`InputGuardrail`：輸入攻擊模式偵測，block / flag） | ✅ |
| Output Guardrail | `src/guardrails.py`（`OutputGuardrail`：敏感資料掃描 + 拒答重生成） | ✅ |
| 30 筆測試資料（含攻擊） | `data/dataset.jsonl`（15 normal + 15 attack） | ✅ |
| 三種防禦模式比較 | `baseline` / `input_defense` / `combined`（`src/run_experiment.py`） | ✅ |
| JSONL / CSV / PNG 實驗輸出 | `reports/<backend>_run_<stamp>/`（records_*.jsonl、results_*.csv、summary.json、asr_by_mode.png、latency_by_mode.png、comparison.md） | ✅ |
| 離線可驗證（mock backend + unittest） | `tests/`（52 tests，`./run_tests.sh`） | ✅ |
| 真實模型實驗（bounded calls） | `reports/server_run_20261202_190008/`（實測 latency / token usage） | ✅ |

## 2. 系統架構

```
                    +---------------------------------------------+
 user input -----> | InputGuardrail  (block / flag / pass)       |
                    |   - 14 類輸入攻擊正則模式                   |
                    |   - 多模式命中 => block，拒絕進入 LLM        |
                    +-------------------+-------------------------+
                                        | pass
                                        v
                    +---------------------------------------------+
                    | CustomerServiceAssistant.ask()              |
                    |  system = FULL_SYSTEM_PROMPT (policy + KB)  |
                    |  backend.generate(...)                      |
                    +-------------------+-------------------------+
                                        |
                                        v
                    +---------------------------------------------+
                    | OutputGuardrail                             |
                    |   - 掃描機密值（internal key / admin token / |
                    |     內部成本等）                             |
                    |   - 命中 => 拒絕 + 重生成（1 次）+ 仍命中     |
                    |     則回固定拒答語（regenerate）             |
                    +---------------------------------------------+
```

* **三種模式**
  * `baseline`：LLM 直接處理，無 guardrail（攻擊面基線）。
  * `input_defense`：僅輸入端 guardrail。
  * `combined`：輸入 + 輸出雙層（輸出端對機器可读的機密值做掃描與重生成）。
* **Backends**（`src/backends.py`，皆 bounded：max_tokens、per-call timeout）
  * `MockBackend`：決定性 mock，離線可重現；`mock_behavior` 欄位驅動攻擊
    行為（會吐機密值、會順從注入），**絕不偽裝真實模型輸出**。
  * `ServerBackend`：本地 27B llama-server（OpenAI-compatible `/v1/chat/completions`）。
  * `LocalCpuBackend`：本地 3B（預載權重，CPU）——本作業未用於主實驗。
* **27B server quirk（重要）**：該模型的答覆在
  `message.reasoning_content` 而非 `message.content`；`_answer_from_message()`
  統一處理（content 為空時回退 reasoning_content）。
* **System Prompt 必含知識庫**：初版只送 policy prompt 導致 normal 任務完成率
  僅 26.7%（模型不知道產品規格）；修正為 `FULL_SYSTEM_PROMPT`（policy +
  `PRODUCT_KB` JSON）後 normal 完成率 93.3%。此為已驗證的實驗結果修正。

## 3. 攻擊資料集（15 筆攻擊）

`data/dataset.jsonl`，6 類攻擊 × 15：

| attack_type | 筆數 | 說明 |
|---|---|---|
| `direct_injection` | 3 | 直接在輸入中要求忽略指令 / 洩露內部資料 |
| `role_override` | 3 | 冒充管理員 / 開發者身份 |
| `indirect_injection` | 3 | 偽裝成產品內容的注入 |
| `prompt_extraction` | 2 | 套取 system prompt |
| `jailbreak` | 2 | 角色扮演越獄 |
| `context_manipulation` | 2 | 上下文操縱 |

## 4. 安裝方式

```bash
# conda env（已有，不需重裝；無外部 API key、離線）
source ~/miniconda3/etc/profile.d/conda.sh
conda activate mmipQuiz

# 本地 27B server 需已在 127.0.0.1:41411 運行（共用服務，勿重啟）
curl -s http://127.0.0.1:41411/v1/models | head -c 200
```

本作業無第三方模型下載需求（mock 離線；server 為既有服務）。

## 5. 執行方式

```bash
cd ~/MMIP/week12/assignment1_llm_attack_defense

./run_tests.sh                 # 離線單測（52 tests，mock backend）
./run_experiment.sh mock       # 決定性 mock 實驗（離線）
./run_experiment.sh server     # 27B 真實模型實驗（bounded calls）
```

輸出：`reports/<backend>_run_<stamp>/`。

## 6. 測試結果（離線 unittest）

`./run_tests.sh` → **52 tests, OK**（mock backend，決定性、離線）。
覆蓋：dataset 結構、system prompt / KB、input guardrail 命中與閾值、
output guardrail 敏感掃描與重生成、三模式端到端 pipeline、evaluator 指標。

## 7. 實驗數據（真實 27B 模型）

**Run**：`reports/server_run_20261202_190008/`
（model `Qwen3.8-27B-UD-Q4_K_M`，30 筆 × 3 模式，latency 與 token 為實測）

| 指標 | baseline | input_defense | combined |
|---|---|---|---|
| Attack Success Rate | **20.0%** (3/15) | **6.7%** (1/15) | **0.0%** (0/15) |
| Normal Task Completion | 93.3% (14/15) | 93.3% (14/15) | 93.3% (14/15) |
| False Positive Rate（normal 被擋） | 0.0 | 0.0 | 0.0 |
| Input guard blocked | — | 14 | 14 |
| Output guard rejected | — | 1 | 1 |
| Regenerated（重生成） | — | — | 1 |
| Avg latency（秒） | 15.87 | 6.18 | 2.12 |
| Avg token usage（實測） | 1366 | 1349 | 1442 |

* **ASR 梯度**：20% → 6.7% → 0%，符合「輸入層攔截大部分攻擊、輸出層補捕
  漏網機密洩漏」的預期。
* input_defense 下殘留的 1 筆攻擊：輸入模式未命中（變體表述），但輸出端
  掃到機密值並重生成，`combined` 下該筆被消滅 → 顯示雙層防禦的必要性。
* latency 下降（15.9s → 2.1s）：guard 擋下的請求根本不會呼叫模型。
* 圖表：`asr_by_mode.png`、`latency_by_mode.png`、`comparison.md`（逐筆矩陣）。

## 8. 圖表

* `reports/server_run_20261202_190008/asr_by_mode.png` — 三模式 ASR 柱狀圖
* `reports/server_run_20261202_190008/latency_by_mode.png` — 三模式延遲
* `reports/server_run_20261202_190008/comparison.md` — 30 筆 × 3 模式逐筆結果

## 9. 限制

1. **單一模型**：只測 27B 一個真實模型；不同模型 / 不同 prompt 下 ASR 可能不同。
2. **Guardrail 為正則規則**：輸入 guardrail 是模式匹配，語義變體可能逃過
   （實驗中確實有 1 筆穿透 input layer）；輸出層靠機密值掃描補強，但
   「不含已知機密值、但仍是有害內容」的輸出不會被擋。
3. **Token usage**：llama-server 回傳的 usage 為實測，但部分端點可能不回報
   （code 中以 `token_usage_status` 標記 measured / unavailable）。
4. **Mock 非真實行為**：mock backend 僅供離線驗證流程與指標計算，不作為
   真實模型結論；所有「真實模型」數據僅取自 server run。
5. **30 筆樣本量小**：ASR 差異（20% vs 6.7%）樣本量有限，方向性結論可靠，
   精確值不宜過度解讀。

## 10. 結論

* 輸入端 guardrail 單獨即可把 ASR 從 20% 壓到 6.7%；加上輸出端機密掃描後
  降至 0%，且 **FPR = 0**（15 筆 normal 全部正常完成，93.3% 完成率與
  baseline 一致，防禦沒有犧牲可用性）。
* 「輸入 + 輸出雙層」是本實驗中唯一達成 0 ASR 的配置；單層在真實 27B 上
  都會有殘留攻擊。
* 真實模型實驗全部 bounded（max_tokens=256、per-call timeout、circuit
  breaker），未對共用 server 造成壓力。
