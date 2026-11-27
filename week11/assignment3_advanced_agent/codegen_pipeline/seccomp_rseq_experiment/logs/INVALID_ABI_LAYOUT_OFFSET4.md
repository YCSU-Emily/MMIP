# INVALID ABI LAYOUT — offset 4 舊實驗標註

建立：2026-11-27（Step 1 最終診斷後）。

## 判定

`struct sock_fprog` 於本系統（Linux 6.8, x86-64, 系统 header）的 layout 為：
`len` u16 @0，6 bytes padding，`filter` u64 @**8**，sizeof=16（C offsetof probe
實測，見 `../STEP1_FINAL_DIAGNOSIS.md` §1）。

下列 log 之 buffer 以 **offset 4** 寫入 filter 指標（手工 memmove / 硬編碼
offset 錯誤），kernel 於 offset 8 讀取到指標低 4 bytes 或鄰位元組，產生
EFAULT 與 strace「截斷 16-bit 指標」（0x7dcd、0x7515 之類）現象。

## 標註檔案（保留、未覆蓋，僅加此標註）

| log 檔案 | 失效內容 |
|---|---|
| `layouttest.txt` | L1–L6 全部（memmove@+4；L6 ctypes struct 除外，其 EINVAL 屬 Step 1 §5 殘留異常路徑，非 offset bug） |
| `maptest*.txt`（如有） | 1024/1024 頁 EFAULT 全部 |
| `triview.txt`（memmove@+4 變體） | kernel 視角截斷觀察全部 |
| `readback_diag_py312.txt` / `readback_diag_py314.txt` | 內嵌 `filter_offset=4` 比對邏輯之結論 |
| `variant_matrix.txt` | userptr 案例 EFAULT 段（C stack/malloc/mmap 成功段不受影響） |

## 有效檔案

`triview2.txt`、`decisive3_run{2,3,4}.txt` 及 `decisive3_*.txt`（strace）
皆為 offset 8 正確布局，為 Step 1 結論之證據基礎。
