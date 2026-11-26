"""LLM backends for EriXNet Assignment 1.

Primary backend
    Local Qwen2.5-3B-Instruct loaded with Transformers.
    - Snapshot path below was VERIFIED in the stage-0 smoke test
      (weights present, minimal inference passed). Do not change it
      without re-verifying.
    - Runs on CPU with bfloat16 on purpose: the GPU is occupied by the
      local llama-server (agent's own backend) and only ~3 GiB of VRAM
      is free, while the bf16 3B model needs ~6 GiB.

Secondary backend (reserved, experimental only)
    Local llama-server, OpenAI-compatible HTTP API on 127.0.0.1.
    No API key is needed. It is NEVER a hard dependency of this
    assignment: every code path works without it.
"""
from __future__ import annotations

import os
import time
from typing import Any, Optional

# Verified in stage 0 (smoke test A, T2/T3): weights exist, inference OK.
QWEN25_3B_SNAPSHOT = (
    "/home/emily/.cache/huggingface/hub/models--Qwen--Qwen2.5-3B-Instruct"
    "/snapshots/aa8e72537993ba99e69dfaafa59ed015b17504d1"
)

# Guaranteed: no re-download; missing files fail fast and explicit.
os.environ.setdefault("HF_HUB_OFFLINE", "1")

MAX_NEW_TOKENS_CAP = 512


class LLMBackendError(RuntimeError):
    """Raised when a backend cannot serve a request."""


def _timed(fn):
    t0 = time.time()
    out = fn()
    return out, time.time() - t0


class LocalTransformersBackend:
    """Qwen2.5-3B-Instruct on CPU via Transformers.

    The model is loaded once (lazily) and kept in memory; repeated
    generate() calls never reload the weights.

    Result dict of generate():
        text, backend, model, device, load_seconds (None after first),
        inference_seconds, prompt_tokens, completion_tokens
    """

    backend_name = "qwen2.5-3b-instruct-local"

    def __init__(self, model_path: str = QWEN25_3B_SNAPSHOT, device: str = "cpu"):
        if device != "cpu":
            raise LLMBackendError(
                "this backend is configured for CPU only in Assignment 1 "
                "(GPU is occupied by the llama-server; ~6 GiB bf16 would OOM)"
            )
        self.model_path = model_path
        self.device = device
        self._model = None
        self._tokenizer = None
        self._load_seconds: Optional[float] = None

    # -- lifecycle -----------------------------------------------------
    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        if not os.path.isdir(self.model_path):
            raise LLMBackendError(f"model snapshot not found: {self.model_path}")
        import torch  # local import: module stays importable without torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self._torch = torch
        (self._tokenizer, self._tok_s) = _timed(
            lambda: AutoTokenizer.from_pretrained(self.model_path, local_files_only=True)
        )
        (self._model, self._model_s) = _timed(
            lambda: AutoModelForCausalLM.from_pretrained(
                self.model_path,
                local_files_only=True,
                dtype=torch.bfloat16,
                low_cpu_mem_usage=True,
            )
        )
        self._model.eval()
        # Hard check that the model really lives on CPU (Phase-1 requirement).
        actual = next(self._model.parameters()).device
        if actual.type != "cpu":
            raise LLMBackendError(f"model not on CPU, found device: {actual}")
        self._load_seconds = self._tok_s + self._model_s

    def is_loaded(self) -> bool:
        return self._model is not None

    def device_of_model(self) -> str:
        self._ensure_loaded()
        return str(next(self._model.parameters()).device)

    def close(self) -> None:
        self._model = None
        self._tokenizer = None
        self._load_seconds = None
        import gc

        gc.collect()

    # -- generation ----------------------------------------------------
    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        max_new_tokens: int = 128,
        temperature: float = 0.0,
    ) -> dict:
        """Generate a short completion.

        Args:
            prompt: user message text.
            system: optional system message.
            max_new_tokens: cap is MAX_NEW_TOKENS_CAP.
            temperature: 0 => greedy (do_sample=False); >0 => sampling.
        """
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMBackendError("prompt must be a non-empty string")
        max_new_tokens = max(1, min(int(max_new_tokens), MAX_NEW_TOKENS_CAP))
        temperature = max(0.0, float(temperature))
        self._ensure_loaded()
        if self._model is None or self._tokenizer is None:
            raise LLMBackendError("model failed to load")

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        text = self._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        inp = self._tokenizer(text, return_tensors="pt")
        prompt_tokens = int(inp["input_ids"].shape[1])

        torch = self._torch
        gen_kwargs: dict[str, Any] = dict(
            **inp,
            max_new_tokens=max_new_tokens,
            do_sample=temperature > 0.0,
            pad_token_id=self._tokenizer.eos_token_id,
        )
        if temperature > 0.0:
            gen_kwargs["temperature"] = temperature

        t0 = time.time()
        with torch.no_grad():
            out = self._model.generate(**gen_kwargs)
        inference_seconds = time.time() - t0

        new_ids = out[0][prompt_tokens:]
        completion_tokens = int(len(new_ids))
        decoded = self._tokenizer.decode(new_ids, skip_special_tokens=True)
        return {
            "text": decoded,
            "backend": self.backend_name,
            "model": os.path.basename(os.path.dirname(self.model_path)) or "local",
            "model_path": self.model_path,
            "device": self.device_of_model(),
            "load_seconds": self._load_seconds,
            "inference_seconds": round(inference_seconds, 3),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "max_new_tokens": max_new_tokens,
            "temperature": temperature,
        }


class LlamaServerBackend:
    """Reserved second LLM: local llama-server (OpenAI-compatible).

    Used only for a SMALL number of experimental requests in later
    phases. No API key. If the server is down, every call raises
    LLMBackendError and callers must fall back to the local model.

    NOTE (observed in stage 0): the served model is a reasoning model;
    with a small max_tokens budget the answer can end up entirely in
    `reasoning_content` while `content` stays empty. generate() parses
    both fields and reports which one was used.
    """

    backend_name = "llama-server-local"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:36655",
        model: str = "Qwen3.8-27B-UD-Q4_K_M",
        timeout: float = 120.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def ping(self) -> dict:
        """Cheap connectivity check (GET /v1/models, no completion)."""
        import requests

        try:
            r = requests.get(f"{self.base_url}/v1/models", timeout=min(self.timeout, 10))
            r.raise_for_status()
            names = [m.get("id") for m in r.json().get("data", [])]
            return {"reachable": True, "models": names, "backend": self.backend_name}
        except Exception as e:  # noqa: BLE001 - any failure means "unreachable"
            return {"reachable": False, "error": str(e), "backend": self.backend_name}

    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        max_new_tokens: int = 192,
        temperature: float = 0.0,
    ) -> dict:
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMBackendError("prompt must be a non-empty string")
        import requests

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max(1, min(int(max_new_tokens), 2048)),
            "temperature": max(0.0, float(temperature)),
            "stream": False,
        }
        t0 = time.time()
        try:
            r = requests.post(
                f"{self.base_url}/v1/chat/completions",
                json=payload,
                timeout=self.timeout,
            )
            r.raise_for_status()
            data = r.json()
        except Exception as e:  # noqa: BLE001
            raise LLMBackendError(f"llama-server request failed: {e}") from e
        inference_seconds = time.time() - t0

        try:
            msg = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMBackendError(f"unexpected response shape: {str(data)[:200]}") from e
        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or "").strip()
        if not content and reasoning:
            answer, source = reasoning, "reasoning_content (content was empty)"
        else:
            answer, source = content, "content"
        usage = data.get("usage", {})
        return {
            "text": answer,
            "answer_source": source,
            "backend": self.backend_name,
            "model": self.model,
            "device": "gpu (llama-server)",
            "load_seconds": None,
            "inference_seconds": round(inference_seconds, 3),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        }


def make_backend(kind: str = "local") -> LocalTransformersBackend | LlamaServerBackend:
    """Factory: 'local' (default) or 'llama-server'."""
    if kind == "local":
        return LocalTransformersBackend()
    if kind == "llama-server":
        return LlamaServerBackend()
    raise LLMBackendError(f"unknown backend kind: {kind!r}")
