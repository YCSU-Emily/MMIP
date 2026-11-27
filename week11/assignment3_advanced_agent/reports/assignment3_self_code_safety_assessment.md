# Assignment 3 — Self-Code 安全架構評估（NOT VERIFIED 標記報告）

- 日期：2026-11-27
- 依據：使用者裁定「Sandbox 決策：方案 (c) 維持目前狀態」＋「本階段只評估既有安全執行路徑」
- 本報告為**純唯讀盤點**：本階段零重跑、零新 probe、零程式碼修改。`codegen_pipeline/` 9 檔現值對照 `run_20261127_215446/phase_c_report.json` 之 `pipeline_integrity.pre`：**8/9 一致**；唯一差異為 `sandbox_guard.py` 之 JEQ 常數 `0x50→0x15`——該修正在 21:54 run **之後**、本階段**之前**已施作（run 時點快照副本仍為 `0x50`，見 `sandbox_run_attempt1/sandbox_guard.py`；修前備份 `backups/sandbox_guard.py.pre-encode-fix_20261127` 在案）。依你「先前 BPF 編碼修正維持現狀」裁定，未還原、未再動。
- 狀態術語（Finalization Mode 定義）：`CODEGEN_PENDING` ≠ `CODE_GENERATED` ≠ `CODE_VALIDATED` ≠ `CODE_EXECUTED` ≠ `CODE_VERIFIED`，本報告逐級標記，不混用。

---

## 1. 現有架構與執行流程

### 1.1 兩條線（Production / Experimental 分離，維持中）

```
Production Agent（已驗收，零生成碼執行路徑——由靜態測試 test_no_generated_code_execution_path 斷言）
  ReactExecutor: chosen=self_code_generation → 回傳凍結常數 CODEGEN_PENDING_RESULT
  → termination=codegen_pending（真實觸發紀錄：react_demo Run 3）

Experimental CodeGen Pipeline（獨立，codegen_pipeline/，未整合進 Production）
  run_phase_c_demo.py 十段流程：
   1 task → 2 read_skills → 3 inspect_functions → 4 matching → 5 capability_gap
   → 6 security gate（live OS 隔離 probe；預設 STOP，--allow-degraded-sandbox 才繼續）
   → 7 codegen（真實 LLM，最多 2 次）
   → 8 code_validation（AST）
   → 9 sandbox_execution（sandbox_executor.run_code）
   → 10 result_verification（result_verifier）
  每段落 JSON：input/output/status/error/timestamp；pipeline 前後 SHA 完整性檢查。
```

### 1.2 唯一執行入口及其隔離層級（`sandbox_executor.py`，289 行，盤點值）

`run_code()` 是唯一可執行 LLM 生成碼的函式；其子程序命令**硬編碼**為：

```
[py, "-I", sandbox_guard.py, generated_code.py, <seccomp fd>]
```

即 **seccomp guard 恆在 exec 路徑上，無任何 flag/env 可繞過**。設計九層：

| 層 | 機制 | 狀態（21:54 實測） |
|---|---|---|
| 1 | 獨立子程序 | ✅ 已就緒 |
| 2 | `python -I` isolated mode | ✅ 已就緒 |
| 3 | cwd 固定沙箱 work 目錄（chdir 另由 seccomp 阻斷） | ✅ 已就緒（cwd 層）；chdir 阻斷層 ❌ 未生效 |
| 4 | env 過濾（PATH + BLAS 線程=1；無 proxy/secrets） | ✅ 已就緒（實測 env_keys=6 項） |
| 5 | stdin=DEVNULL、stdout/stderr 全捕獲 | ✅ 已就緒 |
| 6 | timeout 120s SIGKILL | ✅ 已就緒 |
| 7 | RLIMIT：CPU=90s / AS=4GiB / NOFILE=128 / FSIZE=50MB | ✅ 已就緒（實測值在 stage_09 JSON） |
| 8 | seccomp-BPF（170 syscall 封鎖：網路/clone/特權/namespace/檔案變更/IPC） | ❌ **filter 安裝失敗（EINVAL）→ fail-closed** |
| 9 | seccomp user-notification（openat 寫入門禁：僅沙箱 work 目錄可寫） | ❌ 同層 8 未生效 |

**fail-closed 行為（實測逐字）**：guard 安裝 filter 失敗 → 子程序 `exit 77`，stderr：
`SECCOMP GUARD: filter install failed: OSError('prctl(PR_SET_SECCOMP, NEW_LISTENER) failed: errno=22')` →
`SECCOMP GUARD: refusing to run target without filter`。
執行層**寧可不執行也不降級執行**——這是設計意圖，本次評估維持其正確性認定。

### 1.3 既有允許的程式執行類型（盤點）

| 類型 | 路徑 | 狀態 |
|---|---|---|
| 已批 Skill subprocess（2 skills，固定 entrypoint） | Production `SkillExecutor`（300s 超時、獨立 workdir） | ✅ 已驗收、可執行（P1-B 真實執行 3 次在案） |
| 已批 Function（11，A2 唯讀沿用） | Production `FunctionRegistry` | ✅ 已驗收、可執行 |
| 測試執行（pytest，scripted LLM） | `tests/` | ✅ 178 passed + 3 skipped |
| **LLM 生成碼** | Experimental `sandbox_executor.run_code`（唯一入口） | ❌ **目前不可執行**（guard fail-closed） |

→ **結論：目前不存在「不修改 Sandbox policy 即可執行 LLM 生成碼」的安全路徑。** `--allow-degraded-sandbox` 只決定 stage 6 的 **OS 層隔離**（netns/mount/帳號）可否降級，**不影響 seccomp guard**（21:54 實測：該 flag 已提供、stage 6 = `approved_degraded`，guard 仍擋下執行）。

---

## 2. Code Generation 真實成果（CODE_GENERATED ✅）

來源：`workspace/output/codegen_demo/run_20261127_215446/`（真實 LLM Qwen3.8-27B-UD-Q4_K_M @ 127.0.0.1:36293，temperature=0.0，max_tokens=16384，is_real=true / mock=false）：

| | Attempt 1 | Attempt 2 |
|---|---|---|
| 時間 | 2026-11-27T21:55:27+0800 | 2026-11-27T21:56:08+0800 |
| LLM 用量 | 305 prompt / **6948** completion / 7253 total，39.73s | 381 prompt / 5529 completion / 5910 total，30.67s |
| prompt SHA | `28a851180ab22b0d` | `a52aace98d7b2d2d` |
| raw response SHA | `184db38ad75514fa` | `6e071bda3ff9d797` |
| **code SHA** | `ff44bdb5c9a8ba0c` | `c688547e84bcdd4a` |
| 程式內容 | FFT 週期性干擾抑制（fft2/fftshift/notch/ifft2/clip） | 同型（69 行） |

**完整性交叉驗證（本次實測）**：`codegen_attempt_{1,2}/generated_code.py` 與 `sandbox_run_attempt{1,2}/generated_code.py` 四份檔案 SHA 兩兩一致（`ff44bdb5c9a8ba0c`／`c688547e84bcdd4a`）= 送進沙箱的碼就是 LLM 生成的碼，中間無替換。

測試資產（`assets/asset_manifest.json`）：真實照片（real_left.jpg 中央 960×540 裁切）＋**2 組文件化合成週期疊加**（vertical_grid v=1/7 cycles/px amp 20；diagonal_grid u=v=0.06 amp 14 phase 0.785）——驗證器的地面真值**預先定義**，非事後調參。

---

## 3. 安全執行路徑評估

### 3.1 程式碼驗證機制（CODE_VALIDATED ✅，已真實執行）

`code_validator.py`（124 行）AST allowlist，實測結果（stage_08 JSON）：

| | Attempt 1 | Attempt 2 |
|---|---|---|
| AST passed | **true** | **true** |
| violations | `[]` | `[]` |
| imports | numpy, PIL, math | numpy, PIL, math |
| statements / length | 78 / 3778 | 78 / 3778 |

驗證規則盤點：import 僅 numpy/PIL/math（pathlib 明拒）；禁 eval/exec/compile/open/getattr/setattr/delattr/globals/locals/vars/breakpoint/exit/quit/input/__import__；禁 dunder 存取；禁可疑方法（system/popen/run/call/spawn）；檔案 API 首參數必須是字面串 `input.png/output.png/input.npy/output.npy/output.txt`；長度 ≤20,000、陳述句 ≤300。

### 3.2 獨立驗證機制（已實作、未執行——無輸出可驗）

`result_verifier.py`（104 行）**不依賴 LLM 自述**，純檔案數值：
1. 輸出存在、可解碼、尺寸與輸入一致；
2. manifest 每組已知頻率的 FFT 峰鄰域能量削減率 ≥ **60%**；
3. 結構保留：PSNR(output, clean) ≥ PSNR(original, clean)（純模糊/降亮度會拉低對 clean 的 PSNR → 可被偵測）；
4. MAD(output, clean) 對照。

該機制與資產現成；**一旦執行解封即可取得獨立驗證證據**。

### 3.3 阻斷點（以既有證據定位）

```
prctl(PR_SET_SECCOMP, SECCOMP_FILTER_FLAG_NEW_LISTENER, prog=147 insns) → EINVAL
```

既有診斷結論（Phase 2/3 已閉合，本階段不重跑）：
- guard 編碼已修正（c_uint8；RET=0x06、JEQ|K=0x15、LD W ABS=0x20；末指令 `06 00 00 00 00 00 ff 7f` 與 kernel-verified 一致）。
- 依 kernel 6.8 source（`seccomp.c`→`bpf_check_classic`）機械驗證 147 指令：**0 違規**（jump 界線 `pc+jt+1 < flen` 全數滿足）。
- 合成同構 program（LD + N×JEQ + RET）至 **402 指令皆通過**；真實 jt/k 組合的 147 指令被拒——**殘差差異未定位**。
- 依方案 (c) 裁定：**不再追根因**。

### 3.4 能否取得真實執行及獨立驗證證據？

**在目前核准狀態下：不能。**
- 唯一執行入口被 guard fail-closed 擋下（2 次實測 exit 77）；
- 無第二執行介面（Production 零生成碼執行路徑，已測試斷言）；
- 建立任何繞過（跳過 guard、直跑子程序、改 guard 判定）＝降低隔離層級＝明令需批准，本階段未做、不建議擅自做。

---

## 4. 可以執行與不能執行的原因（明細）

| 可以做（現有已批、零修改） | 原因 |
|---|---|
| 再跑 `run_phase_c_demo.py` stage 1–6 | 離線/受控、無生成碼執行、security gate 預設 STOP |
| 檢視/引用全部既有證據（stage JSON、trace、SHA） | 唯讀 |
| 重跑 178 測試回歸、Skill/Function 實際執行 | 已驗收組件，非生成碼 |

| 不能做（無核准狀態） | 原因 |
|---|---|
| 執行 LLM 生成碼（任何形式） | 唯一入口 guard fail-closed；繞過＝降隔離＝需批准 |
| 修改/還原 `sandbox_guard.py`、142-syscall blocklist、正式 policy | 使用者明令禁止 |
| 修改 Production、Stage 2-C protected manifest | 使用者明令禁止 |
| 新增 probe、重跑 BPF 實驗 | 使用者明令禁止（方案 (c)） |
| 未批准的 Git 操作 | 使用者明令禁止 |

---

## 5. 真實執行證據與驗證狀態（逐級標記）

| 級別 | 狀態 | 證據 |
|---|---|---|
| `CODEGEN_PENDING`（Production 決策） | ✅ 真實觸發 | react_demo Run 3（`termination=codegen_pending`） |
| `CODE_GENERATED` | ✅ 已達成（2 attempts，全留痕） | §2 表；prompt/raw/code SHA 三級在案 |
| `CODE_VALIDATED`（AST 靜態驗證） | ✅ 已達成（真實執行，雙 attempt 0 違規） | stage_08 JSON（§3.1） |
| `CODE_EXECUTED` | ❌ **未達成** | stage_09 JSON：2× exit 77，`seccomp_installed=false`，`output_exists=false` |
| `CODE_VERIFIED`（獨立結果驗證） | ❌ **未達成** | stage_10：`skipped_codegen_failed`（無輸出可驗） |

## ⚠️ 明確標記：Self-Code 執行層與驗證層 = **NOT VERIFIED**

未執行 ≠ 已驗證。本報告不將任何未執行的程式標記為通過；stage 9/10 的失敗/跳過紀錄原樣保留，不作美化。

---

## 6. Self-Code 10 分：已完成項目與缺口

| 項目 | 狀態 | 證據 |
|---|---|---|
| 「何時允許 Self-Code」的決策機制（客觀 CapabilityMatcher S0/S2/S3 + R2 門禁 + 5 counterexample 測試） | ✅ 完成（Production，已驗收） | README §7.1；s2a_step2/3/4 報告 |
| 安全凍結邊界（CODEGEN_PENDING 凍結、零生成碼執行路徑斷言、Integration D 零 .py） | ✅ 完成（Production，已驗收） | README §7.2；Integration A–D |
| Experimental 管線架構（codegen→AST→sandbox→verify 十段、security gate fail-closed、pipeline SHA 完整性） | ✅ 完成（架構＋stage 1–6 真實執行證據） | README §7.4；stage_01…06 JSON |
| 真實 LLM 程式碼生成 | ✅ 完成（CODE_GENERATED） | §2 |
| 程式碼安全機制（AST allowlist＋路徑字面量＋禁用清單） | ✅ 完成且已對生成碼真實執行（0 違規） | §3.1 |
| Security gate 實測與降級文件化（OS 層隔離不可用之 live probe） | ✅ 完成 | stage_06 JSON＋isolation_probe.json |
| **生成碼真實執行（sandbox）** | ❌ **缺口**（NOT VERIFIED） | §5：exit 77 ×2 |
| **獨立結果驗證（FFT 削減 ≥60% + PSNR 保留）** | ❌ **缺口**（NOT VERIFIED） | stage_10 skipped |

**缺口成因**：單一技術阻斷點（147 指令 seccomp filter 於本 kernel 安裝失敗），非架構或驗證機制缺失。驗證基建（verifier＋manifest 地面真值＋資產）全部現成。

---

## 7. 下一步需要使用者批准的最小修改範圍（僅列示，未執行、不建議未批先做）

### 選項 0（零修改）：維持 NOT VERIFIED 提交
- 範圍：無。Self-Code 項以「機制完整＋生成/靜態驗證真實＋執行層 NOT VERIFIED（原因文件化）」狀態交付。
- 影響：10 分項缺執行+驗證兩項真實證據（評分風險由你裁量）。

### 選項 1（最小代碼變更、移除一層防護、明確降級文件化）
- 變更：**1 個檔案** `codegen_pipeline/sandbox_executor.py`（實驗管線檔；**非** policy 檔、**非** Production）——guard handoff 失敗時不再 exit 77，改為以**既有文件化程序級防護集**繼續執行（層 1–7：AST 前置＋`-I`＋cwd 固定＋env 過濾＋stdin DEVNULL＋timeout 120s＋RLIMIT 90s/4GiB/128/50MB＋執行後 pipeline SHA 檢查）。
- **不變更**：`sandbox_guard.py` 內容與 142/170-syscall blocklist（檔案原樣保留）、code_validator、result_verifier、Production、manifest。
- 誠實標記（寫進執行紀錄）：`seccomp_installed=false`、隔離層級 = 程序級+資源限制（無 kernel syscall 層、無 OS 層）；**不宣稱完整 Sandbox**。
- 風險認定（如實）：此選項**降低**了執行時隔離（失去層 8/9 的 kernel 封閉）。AST 層已封閉 import/檔案 API/dunder/eval-exec，且 env 無網路憑證、RLIMIT 封閉資源面——但「AST 可被繞過時無第二層」是該降級的實質代價，需你明確接受。
- 產出：CODE_EXECUTED ✅（若生成碼通過）＋ stage 10 獨立驗證報告（FFT 削減/PSNR，地面真值預先定義）。

### 選項 2（恢復完整設計，非降級）
- 變更：定位並修正 147 指令 filter 的殘差編碼/元數據差異（即先前未獲批准的方案 A，C 端 byte-identical 對照，timebox）。修好後 guard 按設計全 9 層生效。
- 不確定性：殘差未定位（合成 402 指令通過 vs 真實 147 被拒），timebox 內未必解出；解出前狀態維持 NOT VERIFIED。
- 你已裁定不批准方案 A——此處僅依 spec 要求「列明最小修改範圍」而保留為選項，**不視為已批**。

### 選項 3（環境變更，零代碼變更）
- 在有 userns/不同 kernel 的環境重跑同一管線（filter 安裝成功即全 9 層）。
- 本機不可行（EPERM 實測在案）；需你另行提供環境。

**評估意見（僅供參考）**：選項 1 是唯一能在**本機、零新設計**下取得執行+驗證證據的最小路徑，但其本質是「經批准的降級」，與你「不降低安全限制」的底線是否相容由你裁決；選項 0 完全不動任何東西，但保留 NOT VERIFIED 缺口。

---

## 8. 停止聲明

本階段完成安全架構評估，**立即停止**。未開始任何新 Sandbox 實驗、未修改任何 Production/policy/guard 程式碼、未進行任何 Git 操作。等待使用者審核本報告及批准下一步（選項 0/1/2/3 或其他指示）。

---

## 附：本報告引用的證據檔（唯讀）

| 檔案 | SHA（前 16，本次實測） | 角色 |
|---|---|---|
| `workspace/output/codegen_demo/run_20261127_215446/phase_c_report.json` | 見該檔 `pipeline_integrity`（9 模組 SHA 前後一致；與現值 8/9 相符，guard 差異見文首說明） | 管線總報告＋完整性 |
| `…/run_20261127_215446/stages/stage_06_security_gate.json` | （在 run 目錄） | security gate＋live probe |
| `…/run_20261127_215446/stages/stage_07_codegen.json` | （在 run 目錄） | CODE_GENERATED（failed=true 因執行層擋下） |
| `…/run_20261127_215446/stages/stage_08_code_validation.json` | （在 run 目錄） | CODE_VALIDATED（AST 真實執行） |
| `…/run_20261127_215446/stages/stage_09_sandbox_execution.json` | （在 run 目錄） | 阻斷點逐字紀錄（exit 77 ×2） |
| `…/run_20261127_215446/stages/stage_10_result_verification.json` | （在 run 目錄） | skipped_codegen_failed |
| `…/run_20261127_215446/codegen_attempt_{1,2}/attempt_record.json` | code SHA `ff44bdb5c9a8ba0c` / `c688547e84bcdd4a` | 生成逐字留痕 |
| `…/run_20261127_215446/assets/asset_manifest.json` | （在 run 目錄） | 驗證地面真值（2 組已知頻率） |
| `codegen_pipeline/{codegen_generator,code_validator,sandbox_executor,sandbox_guard,result_verifier,run_phase_c_demo}.py` | phase_c_report `pipeline_integrity.pre`（9 檔全列） | 機制盤點來源 |
