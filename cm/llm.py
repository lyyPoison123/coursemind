from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Protocol

from .config import Config


class LLMError(RuntimeError):
    pass


class ChatLLM(Protocol):
    def chat(self, messages: list[dict]) -> str: ...


def _repair_bad_json_escapes(s: str) -> str:
    r"""Turn a lone backslash before letters (often LaTeX, e.g. \int) into \\.
    Valid JSON escapes (\" \\ \/ \b \f \n \r \t \u) are kept as-is."""
    out: list[str] = []
    in_str = False
    i = 0
    while i < len(s):
        ch = s[i]
        if not in_str:
            out.append(ch)
            if ch == '"':
                in_str = True
            i += 1
            continue
        if ch == "\\":
            nxt = s[i + 1] if i + 1 < len(s) else ""
            if nxt and nxt in '"\\/bfnrtu':
                out.append(ch)
                out.append(nxt)
                i += 2
            else:
                out.append("\\\\")
                i += 1
            continue
        if ch == '"':
            in_str = False
        out.append(ch)
        i += 1
    return "".join(out)


def _json_loads_lenient(candidate: str) -> dict:
    try:
        obj = json.loads(candidate)
    except json.JSONDecodeError:
        obj = json.loads(_repair_bad_json_escapes(candidate), strict=False)
    if not isinstance(obj, dict):
        raise ValueError("JSON is not an object")
    return obj


def extract_json_object(text: str) -> dict:
    """Extract one JSON object from a model reply (tolerant of code fences)."""
    if not isinstance(text, str):
        raise ValueError("model reply is not text")
    t = text.strip()
    if t.startswith("```"):
        # drop an opening fence (``` or ```json) and its closing fence
        t = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", t)
        t = re.sub(r"\s*```\s*$", "", t).strip()
    try:
        return _json_loads_lenient(t)
    except (json.JSONDecodeError, ValueError):
        pass
    # tolerate leading prose: find the first balanced object from the first '{'
    start = t.find("{")
    if start < 0:
        raise ValueError("no JSON object in reply")
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = t[start : i + 1]
                try:
                    return _json_loads_lenient(candidate)
                except (json.JSONDecodeError, ValueError) as e:
                    raise ValueError(str(e)) from e
    raise ValueError("unbalanced JSON object in reply")


class OpenAICompatibleLLM:
    """Works with Ollama's /v1 API and any OpenAI-compatible chat endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key_env: str,
        temperature: float = 0.2,
        max_tokens: int = 1600,
        timeout: float = 600,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout

    def chat(self, messages: list[dict]) -> str:
        url = self.base_url + "/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        key = os.environ.get(self.api_key_env) if self.api_key_env else None
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:1000]
            if e.code == 400 and "max_tokens" in detail and "max_completion_tokens" in detail:
                payload.pop("max_tokens", None)
                payload["max_completion_tokens"] = self.max_tokens
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        body = resp.read().decode("utf-8")
                except Exception as e2:
                    raise LLMError(f"LLM 请求失败（{url}）：{e2}") from e2
            else:
                raise LLMError(
                    f"LLM 请求失败（{url}）：HTTP {e.code} {detail}. "
                    "检查 provider / base_url / model / API key。"
                ) from e
        except Exception as e:
            raise LLMError(f"LLM 请求失败（{url}）：{e}") from e
        try:
            obj = json.loads(body)
            return obj["choices"][0]["message"]["content"] or ""
        except Exception as e:
            raise LLMError(f"无法解析 LLM 返回的 JSON：{body[:500]}") from e


class MlxLLM:
    """Local MLX inference on Apple Silicon. The heavy import is lazy."""

    def __init__(self, model_path: str, temperature: float = 0.2, max_tokens: int = 1600):
        try:
            from mlx_lm import load, generate
            from mlx_lm.sample_utils import make_sampler
        except Exception as e:  # pragma: no cover - optional local runtime
            raise LLMError(
                "provider=mlx 需要安装 mlx-lm：`pip install mlx-lm`。"
                " 也可以把 config 改成 provider=ollama/openai。"
            ) from e
        if not os.path.exists(model_path):
            raise LLMError(f"MLX 模型目录不存在：{model_path}")
        self.path = model_path
        self.max_tokens = max_tokens
        self.temperature = temperature
        try:
            self._model, self._tokenizer = load(model_path)
            self._generate = generate
            self._sampler = make_sampler(temp=temperature) if temperature and temperature > 0 else None
        except Exception as e:  # pragma: no cover
            raise LLMError(f"加载 MLX 模型失败：{e}") from e

    def chat(self, messages: list[dict]) -> str:
        try:
            try:
                prompt = self._tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True
                )
            except Exception:
                # Some older tokenizers do not have a chat template.
                prompt = "\n\n".join(
                    f"[{m.get('role', 'user')}]\n{m.get('content', '')}" for m in messages
                ) + "\n\n[assistant]\n"
            kwargs: dict[str, Any] = {
                "max_tokens": self.max_tokens,
                "verbose": False,
            }
            if self._sampler is not None:
                kwargs["sampler"] = self._sampler
            return self._generate(self._model, self._tokenizer, prompt=prompt, **kwargs) or ""
        except Exception as e:  # pragma: no cover
            raise LLMError(f"MLX 生成失败：{e}") from e


def get_llm(cfg: Config) -> ChatLLM:
    p = (cfg.provider or "").lower()
    if p in ("ollama", "openai", "openai_compatible", "openai-compatible"):
        return OpenAICompatibleLLM(
            base_url=cfg.base_url,
            model=cfg.model,
            api_key_env=cfg.api_key_env,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
        )
    if p == "mlx":
        return MlxLLM(str(cfg.resolve_model_path()), temperature=cfg.temperature, max_tokens=cfg.max_tokens)
    raise LLMError(f"未知 provider: {cfg.provider!r}（可用：ollama / openai / mlx）")
