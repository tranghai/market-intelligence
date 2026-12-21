"""Embedding models behind one interface. Draft by Claude, 2026-12-21.

MI_EMBEDDER=bge-m3 (default): BAAI/bge-m3 through FlagEmbedding, dense (1024, normalised) and
sparse (lexical weights) vectors, matching the two named vectors of the Qdrant collection.
Install it with `pip install -e .[embed]`; it brings torch. The model (about 2.3 GB) is
downloaded from Hugging Face on first use; MI_EMBED_MODEL_PATH can point to a local copy.
It runs on the GPU in fp16 when torch sees CUDA, otherwise on the CPU.

MI_EMBEDDER=hash: a tiny bag-of-words stand-in for tests and dry runs, never for real retrieval.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from dataclasses import dataclass
from typing import Protocol

DENSE_SIZE = 1024


@dataclass
class Vectors:
    dense: list[float]
    sparse_indices: list[int]
    sparse_values: list[float]


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[Vectors]: ...


def embedder_name() -> str:
    """The name written to doc.document_chunks.embedding_model, without loading the model."""
    return "hash-test" if os.environ.get("MI_EMBEDDER", "bge-m3") == "hash" else "BAAI/bge-m3"


class HashEmbedder:
    name = "hash-test"

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return re.findall(r"\w+", text.lower())

    def embed(self, texts: list[str]) -> list[Vectors]:
        out = []
        for t in texts:
            counts: dict[int, float] = {}
            for tok in self._tokens(t):
                h = int.from_bytes(hashlib.sha1(tok.encode()).digest()[:4], "big")
                counts[h] = counts.get(h, 0.0) + 1.0
            dense = [0.0] * DENSE_SIZE
            for h, c in counts.items():
                dense[h % DENSE_SIZE] += c
            norm = math.sqrt(sum(v * v for v in dense)) or 1.0
            idx = sorted(counts)
            out.append(Vectors([v / norm for v in dense], idx, [counts[i] for i in idx]))
        return out


class BgeM3Embedder:
    name = "BAAI/bge-m3"

    def __init__(self, max_length: int = 1024, batch_size: int = 16) -> None:
        try:
            import torch
            from FlagEmbedding import BGEM3FlagModel
        except ImportError as exc:
            raise SystemExit("BGE-M3 needs the embed extra: python -m pip install -e .[embed]  "
                             f"({exc.__class__.__name__}: {exc})") from exc
        self.max_length = max_length
        self.batch_size = batch_size
        self.model = BGEM3FlagModel(os.environ.get("MI_EMBED_MODEL_PATH") or self.name,
                                    use_fp16=torch.cuda.is_available())

    def embed(self, texts: list[str]) -> list[Vectors]:
        res = self.model.encode(texts, batch_size=self.batch_size, max_length=self.max_length,
                                return_dense=True, return_sparse=True, return_colbert_vecs=False)
        out = []
        for dense, weights in zip(res["dense_vecs"], res["lexical_weights"]):
            idx = sorted(int(k) for k in weights)
            out.append(Vectors([float(x) for x in dense], idx, [float(weights[str(i)] if str(i) in weights
                                                                        else weights[i]) for i in idx]))
        return out


def get_embedder() -> Embedder:
    kind = os.environ.get("MI_EMBEDDER", "bge-m3")
    if kind == "hash":
        return HashEmbedder()
    if kind == "bge-m3":
        return BgeM3Embedder(max_length=int(os.environ.get("MI_EMBED_MAX_TOKENS", "1024")))
    raise SystemExit(f"MI_EMBEDDER must be bge-m3 or hash, not {kind!r}")
