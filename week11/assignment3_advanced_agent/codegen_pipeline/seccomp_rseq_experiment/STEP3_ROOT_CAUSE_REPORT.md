# Assignment 3 — seccomp BPF Opcode Root Cause Final Report（Phase 3）

日期：2026-11-27　範圍：`codegen_pipeline/seccomp_rseq_experiment/`
本階段僅執行唯讀證據稽核與報告文件修正，未修改任何實驗程式、C/Python
source、shared library 或正式程式碼。

---

## 1. 最終根因判定

**Root Cause: CONFIRMED**

Python 實驗代碼在建立 BPF instruction 時錯誤使用 opcode **`0x0600`**
（little-endian bytes `00 06 …`）。正確值為 **`0x0006`**
（`BPF_RET | BPF_K`，`/usr/include/linux/bpf_common.h`：
BPF_RET=0x06、BPF_K=0x00；bytes `06 00 00 00 00 00 ff 7f`）。

kernel 將 `0x0600` 解讀為 `BPF_LD | BPF_W | BPF_X, offset=12`
（class=0/size=W/fmt=X），該指令既非合法 seccomp 首指令（必須是
seccomp_data 的 load），整個單指令程序又無 RET 結尾 → seccomp verifier
拒絕 → `prctl(PR_SET_SECCOMP)` 回傳 **-EINVAL**。

**錯誤來源與傳播路徑**：C `fill()`（`src/variant_install.c` 原始版
L29）的**註解誤植** `/* 0x0600 = RET K */`（代碼本身一直正確寫
`BPF_RET | BPF_K` = 0x0006，故 C 側實驗全部成功）；該錯誤註解值被
傳播至全部 12 處 Python `sf(code=0x0600, …)` 與 3 處手動 bytes
（decisive3.py、malloc_full64.py、path_probe.py），造成全部 Python 側
安裝實驗 EINVAL。

## 2. 六組實驗證據（Phase 2 最終執行）

主證據檔：`logs/phase2_run2.txt`
**SHA-256：`451d309352423698916d43624aee793cfc949ae285a9ec4b32a02cc7b28221eb`**
（本報告編制時重新實測，非引用摘要值）

六組全部：**prctl 回傳 0、無 errno、nfilters=1（安裝成功）**。
「原始 instruction bytes」欄同時列出 C 側 INSN8（child stderr，安裝瞬間
kernel 將讀取的緩衝區）與 Python 側 `insn_bytes`（JSON）——兩者一致。

| case | fprog 來源 | insns 來源 | 原始 instruction bytes | prctl | errno | nfilters |
|---|---|---|---|---|---|---|
| A_stack | C stack（C local） | C stack（C local） | C: `060000000000ff7f` | 0 | —（成功） | 1 |
| B_cbuf | C malloc | C malloc | C: `060000000000ff7f`（dump ×2 一致） | 0 | —（成功） | 1 |
| C_ctype | ctypes（0x7f386102e940） | ctypes（0x7f386102e460） | C: `060000000000ff7f`；Py: `060000000000ff7f` | 0 | —（成功） | 1 |
| D_c_fprog_u_insns | C stack | ctypes（0x7e8d5be2e460） | C: `060000000000ff7f`；Py: `060000000000ff7f` | 0 | —（成功） | 1 |
| E_u_fprog_c_insns | C local（bytes 源 ctypes） | C stack（0x7fffd0559118） | C: `060000000000ff7f`；Py: `060000000000ff7f` | 0 | —（成功） | 1 |
| F_pybytes_insns | C stack | CPython bytearray（0x718c6a4bc970） | C: `060000000000ff7f`；Py: `060000000000ff7f` | 0 | —（成功） | 1 |

控制條件（六組一致）：同一 instruction（0x0006/0x7fff0000）、
`sizeof(sock_fprog)=16`、`filter@8`、`sizeof(sock_filter)=8`
（`src/offset_test` 重跑驗證）、len=1、flags=0、no_new_privs 先行、
同一 C `do_install` 安裝路徑、每組獨立全新 child process、strace
（`-f -e trace=prctl,seccomp`）+ 完整 child stdout/stderr 存檔。

strace 抽樣（kernel 視角，完整 64-bit filter 指標、無截斷）：
```
3895476 prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) = 0
3895476 prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, {len=1, filter=0x7f386102e460}) = 0
```

**決定性翻轉（對比舊執行）**：C_ctype / D / F 在舊 opcode（0x0600）下
均為 -22 EINVAL（舊 log 存檔於 `logs/invalid_bpf_instruction/`）；
opcode 修正後於**相同 allocator**（ctypes arena、CPython bytearray）
全部成功。

### 證據索引（六組）

| 證據 | 路徑（相對實驗目錄） | SHA-256 |
|---|---|---|
| 最終執行 stdout（六組 JSON+strace 摘要） | `logs/phase2_run2.txt` | `451d309352423698916d43624aee793cfc949ae285a9ec4b32a02cc7b28221eb` |
| 首次執行 stdout（opcode 修正後第一跑） | `logs/phase2_run.txt` | `f0c582af0c77fbba80315081249a6c815bc8afbcf35c5a6164365754e66342ff` |
| A：strace / raw | `logs/decisive3_A_stack.txt` / `logs/decisive3_A_stack_raw.txt` | `74ff65bb…181db` / `357024cf…5ad3`（前 8 位；全值見 §4） |
| B：strace / raw | `logs/decisive3_B_cbuf.txt` / `logs/decisive3_B_cbuf_raw.txt` | 見 §4 |
| C：strace / raw | `logs/decisive3_C_ctype.txt` / `logs/decisive3_C_ctype_raw.txt` | `c3676ae8…ddec` / `b71c6515…26cf` |
| D：strace / raw | `logs/decisive3_D_c_fprog_u_insns.txt` / `_raw.txt` | 見 §4 |
| E：strace / raw | `logs/decisive3_E_u_fprog_c_insns.txt` / `_raw.txt` | 見 §4 |
| F：strace / raw | `logs/decisive3_F_pybytes_insns.txt` / `_raw.txt` | `c0d7211e…565b9` / `9643108c…7ba7` |

完整 64 位 SHA-256 全部存於 `backups/phase2_pre/SHA256_AFTER.txt`
（13 項檔案 + 12 項 log）。

## 3. 舊證據失效標記（稽核結果）

- 位置：`logs/invalid_bpf_instruction/`。
- **不刪除、不修改**：10 個舊 log 檔 + `decisive3_run2_strace/`（7 檔）
  內容未改動；原始 SHA-256 全部實測並存檔於該目錄
  `INVALID_BPF_INSTRUCTION.md`（§Phase 3 稽核表）。
- **清單一致性**：標註檔所列檔案與實際目錄內容完全一致（10+1+標註檔）。
- **區分**：
  - **C 側仍有效的歷史結果**：A_stack / B_cbuf / E_u_fprog_c_insns 之
    成功（prctl=0，正確 opcode 0x0006）——維持有效。
  - **Python 側錯誤 opcode 結果（INVALID）**：C_ctype / D / F 之 EINVAL，
    以及 triview2、layouttest、readback_diag（offset-8 段）、
    syscall_probe、percpu、xmatrix_py*、ymatrix、dprobe、path_probe、
    p1b、malloc_full64 的 Python 側 EINVAL——不得作為 allocator、
    memory 或 kernel 行為證據。
  - 另有獨立的 INVALID ABI LAYOUT（offset 4 → EFAULT）存檔，
    見 `logs/INVALID_ABI_LAYOUT_OFFSET4.md`（本次未改動）。

## 4. 第二階段變更稽核（備份 ↔ 修改後對應）

`backups/phase2_pre/`（13 份 `.pre_phase2` 備份 + `SHA256_BEFORE.txt`
+ `SHA256_AFTER.txt`）：

- **備份 ↔ BEFORE 一致（13/13）**：每份備份檔 SHA-256 與
  `SHA256_BEFORE.txt` 對應行完全相同（例：
  `decisive3.py.pre_phase2` = `5b5a339a…d730` = BEFORE 行；
  `variant_install.c.pre_phase2` = `c4bbe4cb…9d1d` = BEFORE 行）。
- **現行檔案 ↔ AFTER 一致（實測抽驗）**：
  - `src/decisive3.py` = `e18ba50ce01fc5bc05f9e15aa7e2727906ff449e73a8239512dfb36b95f9f16a`
  - `src/variant_install.c` = `c060c9bccac78f5603d21a15509f18d626a38b4c33f25bebba83b4057e9bf46f`
  - `src/variant_install.so` = `f0e7d310f4243661312f7659cee7335038afe1abbbdd3b0e2d79061a127c6a15`
  - `logs/phase2_run2.txt` = `451d309352423698916d43624aee793cfc949ae285a9ec4b32a02cc7b28221eb`
  - `logs/decisive3_A_stack.txt` = `74ff65bb93d38d95da7b586bcf2f8f1d2a4590dc473b5a7cc04c8527ae8181db`
  - `logs/decisive3_A_stack_raw.txt` = `357024cf7c1fd5c88f96b514ca8edac607168602f4f2a96b2f42f9004efb5ad3`
  - 其餘 8 項（triview2/layouttest/readback_diag/syscall_probe/
    percpu_worker/variant_driver/p1b/ymatrix/path_probe/dprobe/
    malloc_full64 + B/C/D/E/F strace 與 raw）全值見
    `backups/phase2_pre/SHA256_AFTER.txt`。
- **變更範圍確認**：opcode 值 15 處/12 檔（`0x0600`→`0x0006`，含 2 處
  手動 pack 與 1 處 bytearray）；`variant_install.c` 另加 8-byte INSN8
  dump 儀器（5 個 diag 函數，`do_install` 路徑未變）；`decisive3.py`
  run_case 另加 child stdout+stderr 存檔（服務 spec 3.8）。無其他變更；
  實驗目錄內已無 `0x0600` 殘留（grep 實測 CLEAN）。
- 本階段（Phase 3）**未重新執行**任何會改變實驗 evidence 的測試。

## 5. 最終結論

**A. 已確認根因（CONFIRMED）：**
Python BPF opcode 編碼錯誤——`sf(code=0x0600)` / 手動 bytes
`00 06 …`，正確為 `0x0006` / `06 00 …`。錯誤源自 C `fill()` 註解誤植
並傳播至 Python 實驗程式。修正後 6/6 buffer 配置全部安裝成功。

**B. 已被實驗排除的假說：**
「Python allocator / buffer 來源（ctypes arena、CPython bytearray、
記憶體位址）導致 EINVAL」——Phase 2 中同一批 Python 運行時 buffer 於
正確 opcode 下全部成功；舊 D/E 對照因 opcode 混淆而無效。
ctypes 指標截斷/傳遞問題亦早已排除（strace 64-bit 完整指標）。

**C. 尚未研究的問題（不作推論）：**
本判定僅覆蓋「單指令 RET-ALLOW filter 於本主機
（Linux 6.8.0-146-generic, x86-64, 非 root, no_new_privs 路徑）的
安裝行為」。不得擴大推論至：多指令/跳躍程序的 verifier 行為、
其他 kernel 版本、SECCOMP_RET_USER_NOTIF 路徑、namespace/
mount 隔離、或正式 sandbox policy 的任何安全保證。
正式 sandbox 的驗證屬於作業最終報告（Finalization Mode）範圍，
不屬於本根因報告。

## 6. 停止條件遵守聲明

本階段未：修改任何 C/Python 實驗程式；修改 shared library；
建立或擴充 C-exec Launcher；執行 LLM-generated code；修改 Production；
修改正式 Sandbox policy；修改 Stage 2-C protected manifest；
執行 git add/commit/push；開始任何新階段。
HEAD 維持 `bd55b34`。本階段唯一寫入為三個報告/標註 .md 文件
（本報告、STEP1_FINAL_DIAGNOSIS.md 修正、INVALID_BPF_INSTRUCTION.md
補 SHA 表）。
