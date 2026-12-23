from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


DEFAULT_CONFIG_TEXT = '''# cm configuration

[paths]
root = "."                 # everything below is relative to this file

[llm]
provider = "ollama"        # ollama (OpenAI-compatible local) / openai (any /chat/completions) / mlx
model = "qwen3:4b"
base_url = "http://127.0.0.1:11434/v1"
api_key_env = "CM_API_KEY" # only read for non-local providers
max_tokens = 1600
temperature = 0.2
max_tool_calls = 8

[retrieval]
top_k = 6
max_lecture_chars = 14000
max_attachment_chars = 8000

[asr]
provider = "qwen3-asr"     # local Qwen3-ASR via mlx-qwen3-asr (Apple Silicon)
model = "Qwen/Qwen3-ASR-1.7B"
language = "Chinese"       # empty string = auto-detect
'''


@dataclass
class Config:
    config_path: Path
    root: Path
    inbox: Path
    sources_dir: Path
    notes_dir: Path
    attachments_dir: Path
    recordings_dir: Path
    db_path: Path
    provider: str = "ollama"
    model: str = "qwen3:4b"
    base_url: str = "http://127.0.0.1:11434/v1"
    api_key_env: str = "CM_API_KEY"
    max_tokens: int = 1600
    temperature: float = 0.2
    max_tool_calls: int = 8
    top_k: int = 6
    max_lecture_chars: int = 14000
    max_attachment_chars: int = 8000
    asr_provider: str = "qwen3-asr"
    asr_model: str = "Qwen/Qwen3-ASR-1.7B"
    asr_language: str = "Chinese"

    def resolve_model_path(self) -> Path:
        p = Path(self.model).expanduser()
        return p if p.is_absolute() else (self.root / p).resolve()

    def rel(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.root.resolve()))
        except Exception:
            return str(path)


def default_config_path() -> Path:
    return Path(os.environ.get("CM_CONFIG", "cm.toml")).expanduser()


def load_config(path: str | Path | None = None) -> Config:
    cfg_path = Path(path).expanduser().resolve() if path else default_config_path().resolve()
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"找不到配置文件 {cfg_path}。先运行 `cm init`，或用 --config 指定。"
        )
    data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    root = (cfg_path.parent / data.get("paths", {}).get("root", ".")).resolve()
    llm = data.get("llm", {})
    retrieval = data.get("retrieval", {})
    asr = data.get("asr", {})
    return Config(
        config_path=cfg_path,
        root=root,
        inbox=root / "inbox",
        sources_dir=root / "sources",
        notes_dir=root / "notes",
        attachments_dir=root / "attachments",
        recordings_dir=root / "recordings",
        db_path=root / ".cm" / "kb.sqlite",
        provider=str(llm.get("provider", "ollama")).lower(),
        model=str(llm.get("model", "qwen3:4b")),
        base_url=str(llm.get("base_url", "http://127.0.0.1:11434/v1")).rstrip("/"),
        api_key_env=str(llm.get("api_key_env", "CM_API_KEY")),
        max_tokens=int(llm.get("max_tokens", 1600)),
        temperature=float(llm.get("temperature", 0.2)),
        max_tool_calls=int(llm.get("max_tool_calls", 8)),
        top_k=int(retrieval.get("top_k", 6)),
        max_lecture_chars=int(retrieval.get("max_lecture_chars", 14000)),
        max_attachment_chars=int(retrieval.get("max_attachment_chars", 8000)),
        asr_provider=str(asr.get("provider", "qwen3-asr")).lower(),
        asr_model=str(asr.get("model", "Qwen/Qwen3-ASR-1.7B")),
        asr_language=str(asr.get("language", "Chinese")),
    )


def make_dirs(cfg: Config) -> None:
    for p in (cfg.inbox, cfg.sources_dir, cfg.notes_dir, cfg.attachments_dir, cfg.recordings_dir, cfg.db_path.parent):
        p.mkdir(parents=True, exist_ok=True)


def write_default_config(path: Path, *, force: bool = False) -> bool:
    path = path.expanduser().resolve()
    if path.exists() and not force:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    return True
