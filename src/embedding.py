"""Shared embedding backend for indexing and querying.

FastEmbed runs the configured MiniLM model through ONNX Runtime. It produces
the same 384-dimensional vectors as sentence-transformers but needs a fraction
of the memory, which matters on small hosts such as Render's free tier.

Where ONNX Runtime is unavailable (for example Python 3.15 locally), fall back
to sentence-transformers so development and tests keep working. The model name
still comes only from config.yaml.
"""

from __future__ import annotations

import threading
from typing import Any, Sequence

_LOCK = threading.Lock()
_fastembed_models: dict[str, Any] = {}
_st_models: dict[str, Any] = {}
_fastembed_unavailable: set[str] = set()


def _fastembed_model(model_name: str) -> Any | None:
    """Return a cached FastEmbed model, or None if this backend cannot be used."""
    if model_name in _fastembed_unavailable:
        return None
    if model_name in _fastembed_models:
        return _fastembed_models[model_name]
    try:
        from fastembed import TextEmbedding

        model = TextEmbedding(model_name=model_name)
    except Exception:  # pragma: no cover - depends on platform wheels
        _fastembed_unavailable.add(model_name)
        return None
    _fastembed_models[model_name] = model
    return model


def _sentence_transformer(model_name: str) -> Any:
    """Return a cached sentence-transformers model (the compatibility path)."""
    if model_name not in _st_models:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                "No embedding backend is available. Install `fastembed` "
                "(preferred) or `sentence-transformers`."
            ) from exc
        _st_models[model_name] = SentenceTransformer(model_name)
    return _st_models[model_name]


def embed_texts(texts: Sequence[str], model_name: str) -> list[list[float]]:
    """Embed texts with the configured model, preferring the light backend."""
    documents = list(texts)
    if not documents:
        return []

    with _LOCK:
        model = _fastembed_model(model_name)
        if model is not None:
            vectors = [[float(value) for value in vector] for vector in model.embed(documents)]
            return vectors

        st_model = _sentence_transformer(model_name)
        encoded = st_model.encode(
            documents, batch_size=32, show_progress_bar=False, convert_to_numpy=True
        )
        return [[float(value) for value in vector] for vector in encoded]


def embed_one(text: str, model_name: str) -> list[float]:
    """Embed a single string; kept separate so callers stay readable."""
    return embed_texts([text], model_name)[0]
