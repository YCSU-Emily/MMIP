# Assignment 3 — user namespace 環境可行性評估（唯讀）

- 日期：2026-11-27
- 依據：使用者裁定「選項 3：只批准唯讀環境可行性評估，不批准實際遷移或執行」。
- 方法：**純被動唯讀**（`cat`/`ls`/`which`/`dpkg -l`/`snap list`/`id`/`uname`；**未執行** `unshare`/`bwrap` 或任何測試性命令，未新增 probe，未重跑 BPF 實驗，未修改任何檔案）。既有 probe 輸出直接引用 `isolation_probe.json`（2026-11-27 實測在案）。
- 本報告是**環境可行性評估**，不是 Self-Code 執行；不宣稱任何執行成功。

---

## 1. 現有系統是否支援 user namespace

| 層級 | 狀態 | 證據（本次唯讀） |
|---|---|---|
| Kernel 編譯 | ✅ 支援 | `CONFIG_USER_NS=y`、`CONFIG_NAMESPACES=y`（`/boot/config-6.8.0-146-generic`） |
| sysctl 上限 | ✅ 未停用 | `user/max_user_namespaces=126110`、`user/max_mnt_namespaces=126110`、`kernel/unprivileged_userns_clone=1` |
| **AppArmor 運行時限制** | ❌ **阻擋未特權建立** | `kernel/apparmor_restrict_unprivileged_userns=1`＋`/sys/module/apparmor/parameters/enabled=Y` |
| 實測結果（既有證據，不重跑） | ❌ EPERM | `unshare -r -n true` → `write failed /proc/self/uid_map: Operation not permitted`（rc=1，`isolation_probe.json`）；`bwrap --unshare-net …` → `Failed RTM_NEWADDR: Operation not permitted`（rc=1） |

**結論**：kernel 與 sysctl 層「支援」，但本機（Ubuntu 24.04 裸機）的 **AppArmor 策略禁止未特權、非 confined 行程建立 user namespace**（`apparmor_restrict_unprivileged_userns=1` 為 24.04 預設）。既有 probe 的 EPERM 根因由此唯讀證據解釋——**無需重跑即可定位**。

其他相關 sysctl：`kernel/unprivileged_bpf_disabled=2`（僅限制 `bpf(2)` syscall 之未特權使用；seccomp classic filter 經 `prctl` 安裝，**不受此項影響**，如實記錄以免誤讀）。

## 2. 現有容器是否具備必要權限

**本機沒有任何容器或 VM 運行時**（本次唯讀逐一檢查）：

| 運行時 | 狀態 |
|---|---|
| docker / podman / nerdctl / crictl / containerd / systemd-nspawn / lxc / lxd / qemu-system-x86_64 / gnome-boxes / virt-manager | **全部未安裝** |
| socket（/run/docker.sock、/run/podman、/run/containerd） | 不存在 |
| LXD snap / `/var/lib/lxd` | 未安裝（使用者雖在 `lxd` 群組，為殘留群組成員，無對應安裝） |
| snapd | 存在，但僅基礎組件（core24/firefox/gnome/mesa 等），無 lxd/kvm 相關 snap |

**虛擬化硬體**：CPU 具 `vmx`（40 flags）、`/dev/kvm` 存在（`root:kvm` 660，`kvm` 群組**無任何成員**）→ 硬體支援虛擬化，但無軟體路徑（無 QEMU、無 kvm 群組權限、無免密 sudo——`sudo -n true` → `a password is required`，既有 probe）。

**本機身份**：裸機（PID 1 = systemd、無 `/.dockerenv`、`systemd-detect-virt`=none）→ 不存在「我們已在某個容器內、其宿主有權限」的情境。

**結論**：**不存在現有容器可供使用**；任何容器/VM 路徑都需先安裝運行時＋ sudo 提權加群組——屬環境遷移，**未獲批准，未做**。

## 3. 是否存在符合既有 seccomp policy 的執行環境

**技術澄清（評估關鍵，如實陳述）**：

- seccomp-BPF filter 由行程自身經 `prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER)` 安裝，**不需要 user namespace**。userns 可用性影響的是管線 *附加的* OS 層隔離目標（bwrap 之 netns/mountns），該層本環境已實測不可用且已文件化為降級（stage 6 `approved_degraded`＋`isolation_probe.json`）。
- 因此：**userns 不可用 ≠ seccomp filter 安裝失敗的原因**。filter 安裝失敗（147 指令 program → EINVAL，exit 77 fail-closed，2 次實測）的殘差差異至今未定位（已知 kernel 規則全數通過、合成 402 指令通過、真實 147 指令被拒）；依裁定不追根因。
- 「符合既有 seccomp policy 的執行環境」= filter 安裝能成功之環境。在本機：**不存在第二個可用執行環境**（無容器、無 VM、本機 user session 即唯一環境且已被實測擋下）。
- 若未來以**不同 kernel** 環境（VM/他機）嘗試：行為**未知**（未測試；測試＝執行，未批准）。若 VM 內使用同一 kernel（6.8.0-146-generic），預期行為相同。

**結論**：本機**不存在**立即可用、符合既有 seccomp policy 的執行環境；是否存在於他機**無法在唯讀條件下判定**（判定需實際安裝 filter＝執行）。

## 4. 能否在不修改 guard/policy/Production/manifest 的前提下使用

**能（原則上）**——管線為自足設計，環境搬移**零代碼變更**：

- `sandbox_executor.run_code()` 執行時自行將 `sandbox_guard.py` 複製至沙箱目錄、以 venv python 啟動（`cmd=[py, -I, guard, code, fd]`）——guard 與 policy 檔案原樣搬移即可，不需修改。
- 搬移需求：專案樹＋venv（重建方式已文件化於 `reports/stage2_a/CHECKPOINT.md`）＋python3。
- Production、Stage 2-C protected manifest、seccomp policy（142/170-syscall blocklist 內容）**完全不涉及**。

**但**：「能搬移」≠「已搬移」——實際遷移未獲批准，本報告未做任何遷移。

## 5. 更換環境是否會改變既有安全邊界

**不會降低**（fail-closed 設計保證）：

| 情境 | 結果 | 邊界變化 |
|---|---|---|
| 新環境 filter 安裝**失敗** | guard exit 77、零執行（與本機相同） | 無變化（維持 NOT VERIFIED） |
| 新環境 filter 安裝**成功** | 原設計全 9 層生效（含 kernel 層 syscall 封閉＋openat 寫入門禁） | **提升**至設計原值 |
| OS 層隔離（netns/mount/帳號） | 新環境若有則為**增加**保護層；若無則維持已文件化降級 | 只增不減 |

- 證據鏈為 SHA-256 基礎、**機器無關**：既有證據（stage JSON、trace、生成碼、SHA 總表）在任何環境均可原樣複核；新環境若產生新執行證據，將為新檔案新 SHA，不覆蓋既有紀錄。
- 誠實註記：若於他機產生新執行證據，其「執行環境」與既有紀錄環境不同；既有證據仍以其時點為準。

## 6. 結論

1. **本機無可用 user namespace**（AppArmor `apparmor_restrict_unprivileged_userns=1` 阻擋；kernel/sysctl 層支援但被運行時策略覆蓋）——唯讀證據已完整解釋既有 EPERM，無需重跑。
2. **本機無任何現有容器/VM 運行時**；硬體虛擬化（vmx+/dev/kvm）在、軟體路徑不在。
3. **userns 與 seccomp filter 安裝是兩件獨立的事**：filter 失敗不是 userns 造成的；userns 路徑即使打通也**不能**解除 filter 安裝阻斷（只能補上 OS 層隔離的附加層）。
4. **不存在立即可用的替代執行環境**；他機行為在唯讀條件下無法判定。
5. **環境變更不會降低安全邊界**（fail-closed 保證；只增不減），且管線搬移零代碼變更。
6. **Self-Code 正式狀態維持選項 0**：`CODE_GENERATED` PASS、`CODE_VALIDATED` PASS、`CODE_EXECUTED` **NOT VERIFIED**、`CODE_VERIFIED` **NOT VERIFIED**。本評估**不構成**任何執行成功之宣稱。

## 7. 若使用者希望繼續（最小批准範圍，僅列示，未批先不做）

| 路徑 | 需要的批准與動作 | 不確定性 |
|---|---|---|
| A. 本機 VM（QEMU/KVM） | 安裝 qemu-kvm＋cloud image、`usermod -aG kvm emily`（需 sudo）、設定開機 | 若 VM 用同 kernel → 預期同結果；不同 kernel → filter 行為未知；需再批准執行 |
| B. 他機/雲端（不同 kernel 版本） | 提供環境＋搬移專案與 venv（零代碼變更，§4） | filter 行為未知；需再批准執行 |
| C. 本機解除 AppArmor userns 限制 | 修改 sysctl 或 AppArmor profile（需 sudo） | **即使完成也不能解除 filter 阻斷**（§3）；且屬本機安全設定變更，不建議 |

> 評估意見（僅供參考）：路徑 C 對目標阻斷點無效，不建議；路徑 A/B 屬「環境變更＋執行」兩段式批准，且成功機率取決於未定位之殘差差異是否為 kernel 特定行為——在根因未定位前，**無法給出成功率**（如實陳述）。

---

## 8. 停止聲明

本階段為唯讀環境可行性評估，**已完成並立即停止**。未重跑任何實驗、未新增 probe、未修改任何 Sandbox/policy/Production/manifest 程式碼、未遷移環境、未重跑 Stage 9/10、未 commit/push（Git HEAD 維持 `bd55b34`）。等待使用者審核及批准下一步。

## 附：本次唯讀檢查項目與結果（全數 passives reads）

| # | 檢查 | 結果 |
|---|---|---|
| 1 | `uname -a`＋`/boot/config-6.8.0-146-generic` | 6.8.0-146-generic；CONFIG_USER_NS/SECCOMP/SECCOMP_FILTER/BPF_JIT/NAMESPACES 全 y |
| 2 | `/proc/sys/{user, kernel}/…` 唯讀 | max_user_namespaces=126110；unprivileged_userns_clone=1；**apparmor_restrict_unprivileged_userns=1**；unprivileged_bpf_disabled=2 |
| 3 | AppArmor | enabled=Y |
| 4 | 11 種運行時 `command -v`＋socket 目錄 | 全部未安裝/不存在 |
| 5 | `/dev/kvm`、CPU vmx flags | 存在；vmx×40（kvm 群組無成員） |
| 6 | 容器內判定（PID 1、/.dockerenv、cgroup） | 裸機（systemd，none） |
| 7 | `id` | emily 在 sudo/lxd 群組（sudo 需密碼、lxd 無安裝——既有 probe 在案） |
| 8–10 | dpkg/snap 查 qemu/lxd | 無 qemu/virt 套件；無 lxd snap |
| 9 | `isolation_probe.json` 既有實測 | unshare/bwrap EPERM、sudo 需密碼、無 podman/docker（**引用，未重跑**） |
