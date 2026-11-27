# Self-Code 證據盤點與補救計畫

- 日期：2026-11-27
- 方法：**純唯讀盤點**——本階段零重跑（未重執行 Stage 9/10、未重跑 BPF 實驗）、零新 probe、零程式碼修改、未直接執行任何 generated Python、未修改/刪除/覆寫任何既有 evidence、無 git 操作。所有 SHA-256 於本階段實測（前 16 hex）。
- 依據：既有正式裁定（選項 0：CODE_EXECUTED / CODE_VERIFIED 維持 NOT VERIFIED）＋已驗收報告（安全架構評估、UserNS 環境評估、STEP3 BPF 根因報告）。
- 原則：**CODE_GENERATED / CODE_VALIDATED（生成＋AST）不構成程式執行成功**；本文件不宣稱任何執行成功。

---

## 1. 證據對照表（A–G）

執行目錄：`workspace/output/codegen_demo/run_20261127_215446/`（35 檔案，本盤點逐一核對）。

### A. Agent 自主發現能力不足的紀錄

| 項目 | 值 |
|---|---|
| 證據檔案 | `stages/stage_05_capability_gap.json`（SHA `22c1ff5b49e07ed2`）；佐證 `matcher_rows.json`（`c46aa1619eb7dff6`）；production 路徑佐證 `workspace/output/react_demo/run3_moire_codegen_gate/`（LLM 自主選 `self_code_generation`，termination=`codegen_pending`，零執行） |
| 實際內容 | `gap_determined: true`；`top_non_codegen_final: 0`；`codegen_final: 3`；reason 逐字：「11 Functions + 2 Skills 中沒有任何候選對 frequency-domain moiré 移除有正向分數（G1 domain 不匹配）；僅 self_code_generation final>0 → 判定現有 capability 不足，需 Agent 自行產生程式碼。」 |
| 可支持的評分主張 | Agent 具備**客觀、可追溯的能力缺口判斷**（14 候選 matching 全零 vs codegen>0 → gap 判定）；Self-Code 路徑由 Agent 決策觸發（非人工指定）；production 路徑上同一判斷導向 CODEGEN_PENDING 凍結（零執行）。 |
| 尚不能支持的主張 | 「缺口判斷正確性」的絕對性（僅證明機制運作與紀錄完整）；不直接支持任何執行層主張。 |

### B. LLM 兩次生成 Python 程式碼的原始檔案

| 項目 | 值 |
|---|---|
| 證據檔案 | `codegen_attempt_1/{prompt.txt, llm_raw_response.txt, llm_reasoning_content.txt, generated_code.py(117L), attempt_record.json}`；`codegen_attempt_2/`（同構，generated_code.py 69L）。SHA：attempt1 code `ff44bdb5c9a8ba0c`、raw `184db38ad75514fa`、prompt `28a851180ab22b0d`、record `4c07f1d960072504`；attempt2 code `c688547e84bcdd4a`、raw `6e071bda3ff9d797`、prompt `a52aace98d7b2d2d`、record `b1ac247fdc62dd11` |
| 實際內容 | LLM＝本地開源 `Qwen3.8-27B-UD-Q4_K_M`（`is_real: true, mock: false`，temperature 0.0，max_tokens 16384）；attempt1：305 prompt/6948 completion tokens、39.73s；attempt2：381/5529、30.67s；`stage_07_codegen.json`（SHA `814e81685f3a4ba3`）：`attempts: 2`、完整 prompt/raw/code SHA 鏈。attempt_record 內嵌 64 位 code SHA（`ff44bdb5…cdf6`／`c688547e…06d8`）。 |
| 可支持的評分主張 | **CODE_GENERATED＝PASS**：真實 LLM（非 mock）兩輪生成完整可執行語法的 Python 程式碼，原始 prompt/回應/推理/代碼/用量/時長全數持久化且 SHA 可複核。 |
| 尚不能支持的主張 | 程式碼**功能正確**（未經執行，無輸出可對照）；程式碼**可通過沙箱執行**（見 D）。 |

### C. 兩次 AST 安全檢查 PASS 證據

| 項目 | 值 |
|---|---|
| 證據檔案 | `stages/stage_08_code_validation.json`（SHA `43908940b7c0b108`） |
| 實際內容 | attempt1 AST：`passed: true, violations: []`，imports＝numpy/PIL/math，78 statements / 3778 chars，calls 白名單（fft2/fftshift/ifft2/save/…）；attempt2 AST：`passed: true, violations: []`，44 statements / 2164 chars。**同一檔案內並列**該 attempt 的 execution 紀錄（exit 77）——AST PASS 與執行失敗在單一紀錄中分列，未互相混淆。 |
| 可支持的評分主張 | **CODE_VALIDATED＝PASS**：兩份生成代碼皆通過靜態白名單驗證（import/call/statement 全數列舉在案）；驗證為独立靜態步驟，先於執行。 |
| 尚不能支持的主張 | **AST 通過 ≠ 執行安全、更 ≠ 執行成功**——AST 僅覆蓋靜態白名單，不覆蓋運行時行為（syscall、資源、輸出內容）。 |

### D. 兩次 Stage 9 Sandbox exit 77 原始紀錄

| 項目 | 值 |
|---|---|
| 證據檔案 | `stages/stage_09_sandbox_execution.json`（SHA `f0138298b8918f19`）；沙箱目錄 `sandbox_run_attempt1/`、`sandbox_run_attempt2/`（各含 `generated_code.py`、`sandbox_guard.py` 執行時點快照、`work/input.png`） |
| 實際內容 | 2×`{ok:false, exit_code:77, stdout:"", seccomp_installed:false, seccomp_handoff:"failed: no fd received", output_exists:false, output_size:0}`；rlimits 在案（cpu 90s / as 4 GiB / nofile 128 / fsize 50 MiB）；duration 0.04/0.036s（fail-fast，無部分執行）；`py_exe`＝專案 venv。 **SHA 鏈交叉驗證（本盤點實測）**：`sandbox_run_attemptN/generated_code.py` 之 SHA ≡ `codegen_attempt_N/generated_code.py`（`ff44bdb5c9a8ba0c`／`c688547e84bcdd4a`）→ 生成＝AST 驗證＝沙箱提交，**同一位元組流**。 |
| 可支持的評分主張 | Sandbox 執行機制**存在且被實際調用**（非紙面設計）；guard **fail-closed 行為如實生效**（filter 未安裝成功 → 拒執行目標 → 零輸出、零副作用）；執行嘗試有完整原始紀錄（含 rlimits、環境、時長）。 |
| 尚不能支持的主張 | **CODE_EXECUTED**——两次嘗試皆未產生任何執行輸出（`output_exists:false`）；exit 77 是 guard 拒執行碼，**不是**程式碼執行失敗碼，但對評分而言兩者皆＝「未執行成功」。 |

### E. seccomp errno=22 原始 stderr

| 項目 | 值 |
|---|---|
| 證據檔案 | 無獨立 stderr 檔案；原始 stderr **逐字存於三處 JSON 紀錄**（內容完全一致）：`stage_09_sandbox_execution.json`（`f0138298b8918f19`）、`stage_08_code_validation.json`（`43908940b7c0b108`）、`codegen_attempt_*/attempt_record.json`（`4c07f1d960072504`／`b1ac247fdc62dd11`） |
| 實際內容（逐字） | `SECCOMP GUARD: filter install failed: OSError('prctl(PR_SET_SECCOMP, NEW_LISTENER) failed: errno=22')`＋`SECCOMP GUARD: refusing to run target without filter` |
| 關鍵背景（本盤點新核實，與已驗收安全評估一致） | **21:54 run 的沙箱快照 guard（`sandbox_run_attempt1/sandbox_guard.py` L108）仍為 `_BPF_JEQ_K = 0x50`**（已知無效編碼；正確值 `0x15`）；編碼修正（`0x50→0x15`）於該 run **之後**才施於工作樹（現行 L108＝`0x15`，修前備份 `backups/sandbox_guard.py.pre-encode-fix_20261127` 在案）。STEP3 根因報告（`e47873774e49219b`）已確認「無效 opcode → verifier 拒絕 → EINVAL」為已確認根因類別；已驗收安全評估另記載：修正後編碼之**合成同構 program 至 402 指令安裝通過**，真實 147 指令程序之殘差差異**未定位**（依裁定不追）。 |
| 可支持的評分主張 | 安裝失敗有**原始、逐字、多副本一致**的 stderr 證據；失敗發生於 guard 自安裝階段（`seccomp_installed:false`），目標程式碼**零執行**；失敗與已知編碼根因類別**相容**。 |
| 尚不能支持的主張 | ①「**環境阻斷**」作為此失敗的**因果歸屬**：被記錄的失敗使用的是含已知編碼缺陷的快照 guard，與已確認根因類別相容；修正後編碼在合成程序上安裝成功（402 指令），顯示本環境可接受修正後編碼之多指令 filter。**修正後編碼的真實 147 指令程序從未在本機測試**（無 21:55 後之實驗產物在案；重跑未批准）——故「環境是阻斷原因」與「修正後 guard 在本機會成功」兩者皆**未被證據支持**，屬未驗證狀態。② 不得將 errno=22 直接宣稱為 kernel/environment 缺陷。 |

### F. Stage 10 skipped_codegen_failed 紀錄

| 項目 | 值 |
|---|---|
| 證據檔案 | `stages/stage_10_result_verification.json`（SHA `3ee20c16ed818090`）；總報告 `phase_c_report.json`（`25101052e44814f8`，pipeline status=`failed_codegen`） |
| 實際內容 | `status: "skipped_codegen_failed"`；`error: "no generated code to verify (codegen stage failed)"`；`input: null, output: null`。註：stage_07 之 stage 級 `failed:true` 是編排器計入下游 sandbox 失敗後的**階段級狀態**（代碼檔案本身已生成並 SHA 在案，見 B）——此為管線書記口徑，不改變 B/C 的生成與 AST 事實。 |
| 可支持的評分主張 | **CODE_VERIFIED＝NOT VERIFIED**：獨立輸出驗證（result_verifier：FFT 頻帶衰減 ≥60%＋PSNR）有設計與實作（`result_verifier.py` 在案）但**从未執行**；跳過原因有原始紀錄且邏輯自洽（無輸出可驗證）。 |
| 尚不能支持的主張 | 任何「輸出已驗證／效果達標」主張；「驗證器就緒」不等於「驗證完成」。 |

### G. 既有 BPF 根因調查及 UserNS 環境盤點報告

| 項目 | 值 |
|---|---|
| 證據檔案 | `codegen_pipeline/seccomp_rseq_experiment/STEP3_ROOT_CAUSE_REPORT.md`（SHA `e47873774e49219b`）、`STEP1_FINAL_DIAGNOSIS.md`（`56fd5671ecdf6faf`）＋實驗 logs/src/backups 全目錄；`reports/assignment3_userns_environment_assessment.md`（`962dc5d146c615e9`）；`reports/assignment3_self_code_safety_assessment.md`（`5b5a8c019bb42eaa`） |
| 實際內容 | STEP3：根因 CONFIRMED（Python BPF opcode `0x0600` 誤用，正確 `0x0006`；源自 C 註解誤植傳播），修正後 6/6 buffer 配置安裝成功；**明確限定scope**：僅覆蓋單指令 RET-ALLOW filter，不得擴大推論至多指令/跳躍程序、USER_NOTIF 路徑、其他 kernel。UserNS 評估：kernel 支援 userns 但 AppArmor `apparmor_restrict_unprivileged_userns=1` 阻擋非特權建立；無容器運行時、無 VM 軟體路徑；**userns 與 seccomp filter 安裝為獨立問題**。安全評估：9 層架構、分層狀態、最小變更範圍（已驗收）。 |
| 可支持的評分主張 | 對阻塞問題有**系統性根因調查**（多組對照實驗、strace、backup、scope 限定）與**環境盤點**（唯讀、全項在案）——支持「阻塞已充分診斷與文件化」之類主張。 |
| 尚不能支持的主張 | 「根因已完全定位」——STEP3 自限定於單指令 filter；多指令/真實程序的殘差未定位（已裁定關閉）；UserNS 不可行**不等於** seccomp 問題已解決。 |

## 2. 六層狀態（正式區分）

| 層級 | 狀態 | 依據 |
|---|---|---|
| Agent 能力不足判斷 | **已完成** | §1-A（gap_determined=true，14 候選 0 分 vs codegen=3；production 路徑同判定導向 CODEGEN_PENDING） |
| LLM 程式碼生成 | **已完成** | §1-B（2 attempts、真實 LLM、SHA 鏈完整）→ **CODE_GENERATED PASS** |
| AST 靜態安全檢查 | **已完成** | §1-C（2×`passed:true, violations:[]`）→ **CODE_VALIDATED PASS** |
| Sandbox 實際執行 | **未完成** | §1-D（2×exit 77，fail-closed 拒執行，零輸出）→ **CODE_EXECUTED NOT VERIFIED** |
| 獨立輸出驗證 | **未完成** | §1-F（skipped_codegen_failed，驗證器未執行）→ **CODE_VERIFIED NOT VERIFIED** |
| seccomp user notification 安裝失敗 | **失敗事實已記錄；「環境阻斷」因果歸屬未獲證據完全支持** | §1-E（errno=22 逐字在案；執行快照含已知編碼缺陷 0x50、與已確認根因類別相容；修正後編碼合成 402 指令通過；修正後真實 147 指令程序未測試） |

> 誠實註記：本階段新核實「21:54 執行快照 guard 含 `0x50`」之事實，與已驗收安全評估（L5/L121/L123）完全一致、無矛盾；此處僅將該事實首次寫入證據對照表的 E 項「尚不能支持」欄位，以精確限定可支持主張的邊界。

## 3. Self-Code 評分證據矩陣（10 分項）

| 內層 | 狀態 | 主要證據（SHA 前 16） |
|---|---|---|
| 能力判斷（S0/S2/S3 客觀 matching） | VERIFIED | 測試層（21 項 PASS，178/3 回歸在案）＋`stage_05_capability_gap.json`（`22c1ff5b49e07ed2`） |
| Self-Code 選擇＋Validator 門禁（R2） | VERIFIED | 測試層（35 項 PASS）＋`stage_06_security_gate.json`（`64aaa399fcc9edf0`，approved_degraded） |
| CODEGEN_PENDING 凍結（production 零執行） | VERIFIED | 測試層（Integration D 零 .py 斷言）＋Run 3（termination=codegen_pending） |
| CODE_GENERATED | **PASS** | `codegen_attempt_{1,2}/`（`ff44bdb5c9a8ba0c`／`c688547e84bcdd4a`）＋`stage_07_codegen.json`（`814e81685f3a4ba3`） |
| CODE_VALIDATED（AST） | **PASS** | `stage_08_code_validation.json`（`43908940b7c0b108`） |
| CODE_EXECUTED | **NOT VERIFIED** | `stage_09_sandbox_execution.json`（`f0138298b8918f19`，2×exit 77） |
| CODE_VERIFIED（獨立輸出驗證） | **NOT VERIFIED** | `stage_10_result_verification.json`（`3ee20c16ed818090`，skipped） |

## 4. 尚缺的驗收條件（NOT VERIFIED → VERIFIED 所需，全部需批准）

1. **環境條件**：seccomp filter（含 `SECCOMP_MODE_NEW_LISTENER`）安裝成功的 Linux 環境（見 §5）；或以已確認根因類別為依據，確認當前工作樹 guard（`0x15`）之真實 147 指令程序在本機或他機的安裝結果。
2. **執行批准**（兩段式）：環境變更批准＋Stage 9/10 重跑批准（現有管線、零代碼變更、fail-closed 維持）。
3. **Stage 9 成功標記**：exit 0、`seccomp_installed:true`、輸出檔案存在（`output_exists:true`）。
4. **Stage 10 成功標記**：result_verifier 通過（FFT 頻帶衰減 ≥60%＋PSNR 保持閾值，預定義 ground truth）。
5. 全程零修改 guard/policy/Production/manifest；新產物新 SHA，不覆蓋既有紀錄。

> 在未獲上述批准前，**正式狀態維持選項 0**（CODE_EXECUTED / CODE_VERIFIED = NOT VERIFIED）。

## 5. 環境需求（僅整理需確認之條件；不修改環境、不提停用安全機制之 workaround）

### 5.1 本機現況（唯讀實測，2026-11-27）

| 條件 | 本機值 | 對目標層影響 |
|---|---|---|
| Kernel | 6.8.0-146-generic（x86-64，裸機） | 失敗簽名 `EINVAL(errno=22)` 之記錄環境 |
| `CONFIG_SECCOMP` / `CONFIG_SECCOMP_FILTER` | y / y | user notification（4.14+ 無獨立 Kconfig，隨 SECCOMP_FILTER 編入）kernel 層就緒 |
| `CONFIG_USER_NS` / `CONFIG_NAMESPACES` / `CONFIG_BPF_SYSCALL` | y / y / y | userns 編譯層就緒 |
| `kernel/apparmor_restrict_unprivileged_userns` | **1**（AppArmor enabled=Y） | 非特權 userns 建立被阻（OS 層隔離層降級）；**不影響** seccomp filter 安裝（prctl 路徑） |
| `kernel/unprivileged_bpf_disabled` | 2 | 僅限 `bpf(2)` syscall 非特權使用；classic seccomp（prctl）不受影響 |
| 容器/VM 運行時 | 無（11 種全未安裝；無 /dev/kvm 群組權限；vmx 硬體在、軟體不在） | 無現有替代環境 |
| 工作樹 guard 編碼 | `_BPF_JEQ_K = 0x15`（已修正；修前備份在案） | 任何環境嘗試必須使用此版本 |

### 5.2 目標環境需確認條件（向老師/環境管理者確認）

1. **Linux x86-64，kernel ≥ 5.0，`CONFIG_SECCOMP_FILTER=y`**（Ubuntu 22.04/24.04 或同等；本機已滿足 kernel 層，失敗在運行時行為）。
2. **seccomp 安裝 smoke probe 可執行權限**（只安裝、即退出；不執行 generated 代碼、不触碰 Production）——用現有 guard 之 147 指令程序做安裝測試，結果即決定 Stage 9 是否可能。
3. **非特權 sufficiency**：seccomp filter 安裝不需 root；若目標機有 SELinux/AppArmor 額外限制，需確認 profile 不阻擋 `prctl(PR_SET_SECCOMP)` 與 eventfd 建立。
4. **（可選，OS 層隔離層增強）user namespace 可用**：`apparmor_restrict_unprivileged_userns=0` 或對應 AppArmor profile；或容器運行時（docker/podman）＋必要權限。此為**加法**保護層，缺省時維持已文件化降級，不影響 seccomp 層。
5. **Python 環境**：venv 可重建（numpy/PIL；重建方式見 `reports/stage2_a/CHECKPOINT.md` 在案紀錄）。
6. **LLM 端點**：OpenAI-compatible 本地端點（現有 127.0.0.1:36293，Qwen3.8-27B-UD-Q4_K_M；或指定替代端點）。

### 5.3 建議向老師提出的環境需求（摘要）

> 本作業 Self-Code 管線已備妥（生成/驗證/沙箱/獨立驗證四層、fail-closed），目前阻塞於 seccomp user-notification filter 安裝失敗（errno=22）。已完成：根因調查（編碼根因已確認並修正；合成多指令程序安裝通過）、環境盤點（AppArmor userns 限制、無容器運行時）。**申請**：
> 1. 一台 Linux x86-64（kernel ≥5.0、SECCOMP_FILTER=y）環境，或確認本機可執行一次 seccomp 安裝 smoke probe（僅安裝、不執行生成代碼）；
> 2. 若 probe 通過：批准現有管線 Stage 9/10 各執行一次（零代碼變更、fail-closed 維持、不降隔離）；
> 3. （可選）user namespace 啟用或容器運行時，以使 OS 層隔離層由降級回復至完整（加法層）。
> 全程不修改 sandbox guard、142-syscall blocklist、Sandbox policy、Production 或 protected manifest。

### 5.4 明確不做（workaround 排除聲明）

不提供、不建議：停用 seccomp、繞過 guard、縮小 blocklist、以無隔離環境直接執行 generated 代碼、降級 seccomp 為 log-only——以上皆屬降低隔離安全性，違反既有裁定。

## 6. 合規聲明

本階段：零重跑（Stage 9/10、BPF 實驗）、零新 probe、零程式碼修改（Production/Sandbox/policy/manifest 全未動）、未執行 generated Python、未修改/刪除/覆寫任何既有 evidence、無 git 操作（HEAD `bd55b34`；A3 全 untracked）。唯一寫入＝本檔。

**完成，停止，等待人工驗收。**
