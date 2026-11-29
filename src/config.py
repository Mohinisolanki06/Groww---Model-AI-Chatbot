"""Load and validate non-secret configuration from config.yaml.

Secrets and the LLM model id come from the environment (via .env).
Configuration is loaded once per process and shared by all phases.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


class ConfigError(RuntimeError):
    """Raised when config.yaml or required environment values are invalid."""


@dataclass(frozen=True)
class EmbeddingConfig:
    model: str


@dataclass(frozen=True)
class VectorStoreConfig:
    provider: str
    persist_directory: str
    collection: str
    distance: str


@dataclass(frozen=True)
class RetrievalConfig:
    top_k: int
    min_score: float


@dataclass(frozen=True)
class ChunkingConfig:
    strategy: str
    chunk_size: int
    chunk_overlap: int


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model_env: str
    default_model: str
    temperature: float

    @property
    def model(self) -> str:
        """Return the model id from the env var named in config.yaml.

        ``default_model`` is only a fallback for hosted deployments that do not
        apply the blueprint's environment variables; an explicit env value wins.
        """
        value = os.environ.get(self.model_env, "").strip() or self.default_model.strip()
        if not value:
            raise ConfigError(
                f"Missing LLM model id. Set {self.model_env} in .env "
                f"(see .env.example)."
            )
        return value

    @property
    def api_key_env(self) -> str:
        """Return the conventional API key variable name for the provider."""
        if self.provider.strip().lower() != "groq":
            raise ConfigError(
                f"Unsupported llm.provider: {self.provider}. Only 'groq' is implemented."
            )
        return "GROQ_API_KEY"


@dataclass(frozen=True)
class Config:
    embedding: EmbeddingConfig
    vector_store: VectorStoreConfig
    retrieval: RetrievalConfig
    chunking: ChunkingConfig
    llm: LLMConfig
    root: Path


def project_root() -> Path:
    """Return the repository root directory."""
    return ROOT


def _require(mapping: dict[str, Any], *keys: str, section: str) -> None:
    for key in keys:
        if key not in mapping or mapping[key] in (None, ""):
            raise ConfigError(f"Missing required config key: {section}.{key}")


def load_config(path: Path | None = None) -> Config:
    """Load config.yaml, load .env, and validate required settings.

    LLM credentials/model are validated lazily via ``config.llm.model`` and
    ``config.llm.api_key_env`` so data-loading phases do not need an API key.
    """
    load_dotenv(ROOT / ".env", override=False)

    # Hugging Face warns about anonymous public-model downloads. This demo only
    # needs the public MiniLM weights, so keep that advisory out of the console.
    # A user-supplied value in .env or the environment still wins.
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    # Keep the ONNX model inside the app directory so a model downloaded during
    # the build is still available to the runtime process on hosted platforms.
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(ROOT / "data" / "fastembed_cache"))

    config_path = path or ROOT / "config.yaml"
    if not config_path.is_file():
        raise ConfigError(f"Config file not found: {config_path}")

    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    for section in ("embedding", "vector_store", "retrieval", "chunking", "llm"):
        if not isinstance(raw.get(section), dict):
            raise ConfigError(f"Missing or invalid config section: {section}")

    _require(raw["embedding"], "model", section="embedding")
    _require(
        raw["vector_store"],
        "provider",
        "persist_directory",
        "collection",
        "distance",
        section="vector_store",
    )
    _require(raw["retrieval"], "top_k", section="retrieval")
    _require(
        raw["chunking"], "strategy", "chunk_size", "chunk_overlap", section="chunking"
    )
    _require(raw["llm"], "provider", "model_env", "temperature", section="llm")

    try:
        top_k = int(raw["retrieval"]["top_k"])
        chunk_size = int(raw["chunking"]["chunk_size"])
        chunk_overlap = int(raw["chunking"]["chunk_overlap"])
        temperature = float(raw["llm"]["temperature"])
        min_score = float(raw["retrieval"].get("min_score", 0.35))
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Numeric config value is invalid: {exc}") from exc

    if chunk_overlap >= chunk_size:
        raise ConfigError("chunking.chunk_overlap must be smaller than chunk_size")

    return Config(
        embedding=EmbeddingConfig(model=str(raw["embedding"]["model"])),
        vector_store=VectorStoreConfig(
            provider=str(raw["vector_store"]["provider"]),
            persist_directory=str(raw["vector_store"]["persist_directory"]),
            collection=str(raw["vector_store"]["collection"]),
            distance=str(raw["vector_store"]["distance"]),
        ),
        retrieval=RetrievalConfig(top_k=top_k, min_score=min_score),
        chunking=ChunkingConfig(
            strategy=str(raw["chunking"]["strategy"]),
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        ),
        llm=LLMConfig(
            provider=str(raw["llm"]["provider"]),
            model_env=str(raw["llm"]["model_env"]),
            default_model=str(raw["llm"].get("default_model", "")),
            temperature=temperature,
        ),
        root=ROOT,
    )
