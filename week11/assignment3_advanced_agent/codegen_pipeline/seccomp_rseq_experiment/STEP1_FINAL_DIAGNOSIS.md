# Step 1 — ABI 最後診斷：最終報告（2026-11-27）

> **⚠️ 修正公告（2026-11-27，Phase 3）：**
> 本報告 §5 與 §7 的「Python 運行時內存 / 未解明 kernel 異常」結論
> **已被撤銷並取代**。根因為 **Python 實驗代碼的 BPF opcode 編碼錯誤**
> （`0x0600`，正確為 `0x0006`）。正式判定見
> `STEP3_ROOT_CAUSE_REPORT.md`。本文件保留全部原始數據（§1–§4、§6）
> 作為歷史記錄，但 §5/§7 的舊解讀僅代表發現 opcode 錯誤之前的認知。
>
> 關鍵背景：本報告 §4 中所有 Python 側案例（C/D/F 之 EINVAL）的 insns
> 均含 **錯誤 opcode 0x0600**（`00 06 …`）；C 側成功案例（A/B/E）均為
> **正確 opcode 0x0006**（`06 00 …`）。D/E 對照同時混雜「insns 位置」
> 與「opcode」兩個變量，當時導出的「insns buffer 位置是差異因子」不成立。

時間上限 20 分鐘（實際 ~25 分鐘，含 decisive3 擴充 3 例）。本報告為 seccomp
「Python 安裝失敗」長除錯的收斂記錄。所有數據為本日（2026-11-27）實際執行結果。

## 1. C ABI layout（verified，C probe，本輪新執行）

probe 源碼：`src/offset_test.c`（gcc，系统 `/usr/include/linux/filter.h`）

```
sizeof(struct sock_fprog) = 16
offsetof(struct sock_fprog, len)     = 0
offsetof(struct sock_fprog, filter)  = 8
sizeof(struct sock_filter)           = 8
```

header（`/usr/include/linux/filter.h`，原文）：
```c
struct sock_fprog {
	unsigned short	len;
	struct sock_filter *filter;
};
```
u16(2) + 6 bytes padding（pointer 需 8-byte alignment）+ u64 filter @8 → 16 bytes。
**先前 offset 4 的判定是錯誤的。**（此結論維持有效。）

## 2. Python ctypes layout（verified，byte-level readback）

`ctypes.Structure _fields_=[("len", c_ushort), ("filter", POINTER(sf))]`
自動生成 C ABI layout：sizeof=16，filter @8（非 packed）。
實測 `fprog_16bytes`（triview2 / decisive3 C_ctype 案例）：
`01000000 00000000 <64-bit pointer LE>` —— padding 6 bytes 為零，
filter 值恰在 offset 8。**ctypes 自動 alignment 正確，無需手動 pad。**
（此結論維持有效。）

## 3. Python / C / strace 三方 byte 比對（同一 buffer、同一 process）

decisive3 `C_ctype`（py3.14, pid 3879202，舊執行）：
- Python 視角 `fprog_bytes` = `010000000000000060247354657b0000`
  （filter@8 = 0x7b6554732460 = insn_addr）
- `insn_bytes` = `000600000000ff7f` ← **[Phase 3 標註] 錯誤 opcode 0x0600；
  正確 RET|K 應為 `060000000000ff7f`**
- C shim `v_diag_install` dump（同 16 bytes，stderr）= 相同
- strace（ptrace PEEKDATA，kernel 視角）decode =
  `{len=1, filter=0x7b6554732460}` → **完整 64-bit 指標，無截斷**

→ **不存在 ctypes 指標截斷 / 傳遞問題。**（此結論維持有效。）
截斷現象（0x7dcd、0x7515）全部來自 offset-4 錯誤布局（見 §6）。

## 4. 舊 opcode（0x0600）下的安裝結果（獨立全新 child process，strace 在案）

| case | fprog 區域 | insns 區域（實際 opcode） | prctl 結果 | nfilters |
|---|---|---|---|---|
| A_stack | C stack | C stack（**0x0006 正確**，C fill()） | **0** | 1 |
| B_cbuf（C malloc 經 v_diag_install 同路徑） | C malloc | C malloc（**0x0006 正確**） | **0** | 1 |
| C_ctype | ctypes | ctypes（**0x0600 錯誤**） | **-22 EINVAL** | 0 |
| D_c_fprog_u_insns | C stack | ctypes（**0x0600 錯誤**） | **-22 EINVAL** | 0 |
| E_u_fprog_c_insns（fprog bytes 自 ctypes 拷貝入 C local） | C stack（bytes 源 ctypes） | C stack（**0x0006 正確**） | **0** | 1 |
| F_pybytes_insns（bytearray＝CPython allocator） | C stack | CPython bytearray（**0x0600 錯誤**） | **-22 EINVAL** | 0 |

strace 原始行（舊 log 已移入 `logs/invalid_bpf_instruction/`）：
```
prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) = 0
prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, {len=1, filter=0x7b6554732460}) = -1 EINVAL
```

## 5. 差異化結論（[已被 Phase 3 取代]）

**[已取代的舊結論]** 「kernel 對 Python 運行時分配的 insns 區域回傳
EINVAL（未解明機制，NOT VERIFIED）。」

**取代後判定**：上表失敗案例的 insns 全部含錯誤 opcode 0x0600
（kernel 解讀為 `BPF_LD|BPF_W|BPF_X offset=12` —— 非合法 seccomp 首指令、
且無 RET 結尾 → verifier 拒絕，與 buffer 所在記憶體區域無關）；
成功案例全部為 0x0006。Phase 2 opcode 修正後，**同一批 Python 運行時
buffer（ctypes arena、CPython bytearray）全部安裝成功**（6/6）——
allocator / 記憶體位址假說被實驗排除。不存在 kernel 側 insns 讀取異常。

## 6. 舊實驗 log 失效標註（兩類，相互獨立）

**A. INVALID BPF INSTRUCTION（opcode 0x0600 → EINVAL）：**
舊 decisive3 全部 Python 側案例（C/D/F）、triview2、layouttest、
readback_diag（offset-8 段）、syscall_probe、percpu、xmatrix_py*、
ymatrix、dprobe、path_probe、p1b、malloc_full64 之 Python 側 EINVAL。
decisive3 舊 log 已移入 `logs/invalid_bpf_instruction/`（內容未改動，
SHA-256 存檔於該目錄 `INVALID_BPF_INSTRUCTION.md`）。

**B. INVALID ABI LAYOUT（offset 4 → EFAULT）：**
以下 log 的 buffer 以 offset 4 寫入 filter 指標：
`logs/layouttest.txt`、`logs/maptest*`、`logs/triview*.txt`（memmove@+4 變體）、
`logs/readback_diag_py31{2,4}.txt`（filter_offset=4 硬編碼段）、
`logs/variant_matrix.txt` 中 userptr 的 EFAULT 段（triview2 起已改用 offset 8）。
標註檔：`logs/INVALID_ABI_LAYOUT_OFFSET4.md`。

## 7. 判定（Phase 3 更新版）

1. ctypes **沒有**指標傳遞問題：layout（offset 8）、指標完整性
   （strace 64-bit 無截斷）、buffer 位元組（三方一致）全部驗證通過。
   （維持有效。）
2. 先前「C 成功、Python 失敗」的對照中：offset 4 手工布局者全部作廢
   （§6-B）；修正 offset 8 後的殘留失敗**全部**由 opcode 0x0600 解釋，
   opcode 修正後消失（Phase 2 六組 6/6 成功）。
   **根因 = Python BPF opcode 編碼錯誤。正式判定見
   `STEP3_ROOT_CAUSE_REPORT.md`。**
3. 對 sandbox 的實際影響：Python 內以正確 opcode 直接安裝 seccomp filter
   **在本主機可行**（Phase 2 的 C/D/F 案例用的就是 Python 運行時 buffer）。
   C-exec launcher 不再是「規避 kernel 異常」的必要理由；其潛在價值
   （集中 policy、pre-exec rlimit/env/cwd 設置）的評估歸於作業最終報告，
   不屬於本診斷範圍。

## 證據檔案

- `src/offset_test.c` / `src/offset_test`（C probe；layout 結論維持有效）
- 舊（INVALID BPF INSTRUCTION）：`logs/invalid_bpf_instruction/`
- Phase 2（有效證據）：`logs/phase2_run.txt`、`logs/phase2_run2.txt`、
  `logs/decisive3_*_raw.txt`（完整 child stdout+stderr 含 C 側 INSN8 dump）、
  重跑的 `logs/decisive3_*.txt`（strace，正確 opcode）
- `src/variant_install.c`（含 dump8 儀器；pre/post SHA 存檔於
  `backups/phase2_pre/SHA256_{BEFORE,AFTER}.txt`）
