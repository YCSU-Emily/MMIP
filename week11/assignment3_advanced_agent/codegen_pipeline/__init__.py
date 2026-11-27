"""codegen_pipeline — Assignment 3 Phase C 獨立管線（非生產程式碼，零生產碼修改）。

完整流程（原始 spec「自行撰寫程式碼的流程」）：
  User Task -> Read Skills -> Inspect 11 Functions -> Capability Matching
  -> No Suitable Capability -> Code Generation (真實 LLM)
  -> Code Validation (AST allowlist) -> Sandbox Execution (subprocess 隔離)
  -> Result Verification (客觀指標) -> Final Response

安全機制（spec 要求 + 誠實記錄限制）：
  - AST 檢查：import allowlist（numpy/PIL/math/pathlib）、eval/exec/compile/
    builtin open/getattr/dunder 禁用
  - subprocess 獨立程序 + -I isolated mode + timeout（SIGKILL）
  - 受限 cwd（沙箱目錄）+ 過濾 env（無 proxy、無 secrets）+ stdin=DEVNULL
  - 限制輸入/輸出檔案位置（相對路徑 input.png / output.png，cwd 固定）
  - 失敗保留完整 log
  限制（誠實記錄）：非容器/namespace 級隔離；AST allowlist + 程序級隔離為
  本環境可達成的最強隔離層級。
"""
