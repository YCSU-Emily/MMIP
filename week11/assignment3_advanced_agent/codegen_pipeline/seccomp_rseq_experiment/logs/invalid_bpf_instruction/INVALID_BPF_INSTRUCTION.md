# INVALID BPF INSTRUCTION — 0x0600 opcode 舊實驗標註

建立：2026-11-27（Phase 2 opcode 修正後）。

## 判定

`BPF_RET | BPF_K`（`/usr/include/linux/bpf_common.h`：BPF_RET=0x06, BPF_K=0x00）
= **0x0006**，little-endian bytes = `06 00 00 00 00 00 ff 7f`。
本目錄內所有舊 Python 實驗使用 `code=0x0600`（bytes `00 06 …`），kernel 解讀為
`BPF_LD|BPF_W|BPF_X offset=12`（seccomp 首指令非法、且無 RET 結尾）→
verifier 拒絕 → **EINVAL**。所有舊 Python 側 EINVAL 結果均由此 opcode 錯誤
完全解釋，**不得作為 allocator、memory 或 kernel 行為的證據**。

C 側實驗（fill() 實際寫 0x0006）不受影響，維持有效。

## 標註檔案（移入本目錄，內容未改動）

decisive3_A_stack.txt … decisive3_F_pybytes_insns.txt（舊 strace）、
decisive3_run{,2,3,4}.txt、decisive3_run2_strace/ —— 其中 Python buffer
案例（C_ctype / D / F 的 EINVAL）屬 INVALID BPF INSTRUCTION；
A/B/E 的 C 側成功結果仍有效（正確 opcode）。

Phase 2 有效證據位於 `../`（非本目錄）：
`phase2_run.txt`、`phase2_run2.txt`、
`decisive3_*_raw.txt`（完整 child stdout+stderr 含 C 側 INSN8 dump）、
重跑的 `decisive3_*.txt` strace（正確 opcode）。

## Phase 3 稽核：目錄清單 vs 標註清單（2026-11-27）

實測目錄內容與上方標註清單**完全一致**（10 個 log 檔 + 1 個子目錄 +
本標註檔）。`decisive3_run2_strace/` 內含 7 檔：decisive3_A_stack.txt、
decisive3_B_cbuf.txt、decisive3_C_ctype.txt、
decisive3_D_c_fprog_u_insns.txt、decisive3_E_u_fprog_c_insns.txt、
decisive3_run2.txt、decisive3_run.txt（同屬 INVALID BPF INSTRUCTION 存檔）。

### 原始 SHA-256（移入後實測，檔案內容未改動）

| 檔案 | SHA-256 |
|---|---|
| decisive3_A_stack.txt | `a77bb3bc6a26428db1f72f5d3ddbce1a2e10636e2116ad610b1ca995444ffb39` |
| decisive3_B_cbuf.txt | `6f100951d25b653377988af034e3eef89845291b8998b9aca88e5821a8bef210` |
| decisive3_C_ctype.txt | `9b4af9bd0d7128b3f8de1d4f93d4535489ea4b0c245e2342cd8852ea9ff55b35` |
| decisive3_D_c_fprog_u_insns.txt | `2ef520e7192dcab5ab61197e4a88750cc772f8f424d04ae55251a2ba7c39896d` |
| decisive3_E_u_fprog_c_insns.txt | `41cc4f8911cf2b0f7f2504ed176b42a7d7731feb8bf4858264ae35d30adbc4bd` |
| decisive3_F_pybytes_insns.txt | `ae46abb0e6bd434b8eb85599d890770ac41aaa9ed50c06f5468f7ade869cdd3d` |
| decisive3_run.txt | `ae132ffeb0f564e04888b67f3e4ba6d840a2622df1c23b6475c26933deb4e06d` |
| decisive3_run2.txt | `1403f3e765b7c0945d8859688dca46772573f75cdb3b9b6274d0cb890cb4b880` |
| decisive3_run3.txt | `f5ad118c1db38486e6487a6dbd3647e5e311c025fa7fb95730259e5159a3e5d5` |
| decisive3_run4.txt | `dd7c08f04df14ff53f0a1ed03ccfee93034716e89804f5484427fdcc7c024af8` |
