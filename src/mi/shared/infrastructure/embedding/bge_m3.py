"""BAAI/bge-m3 through FlagEmbedding: dense (1024, normalised) and sparse (lexical weights) vectors, matching the
two named vectors of the Qdrant collection.

Install it with `pip install -e .[embed]`; it brings torch. The model (about 2.3 GB) is downloaded from Hugging
Face on first use. It runs on the GPU in fp16 when torch sees CUDA, otherwise on the CPU."""
from __future__ import annotations

from mi.shared.application.ports.embedding import Vectors


class BgeM3Embedder:
    name = "BAAI/bge-m3"

    def __init__(self, model_path: str | None = None, max_length: int = 1024, batch_size: int = 16) -> None:
        try:
            import torch
            from FlagEmbedding import BGEM3FlagModel
        except ImportError as exc:
            raise SystemExit("BGE-M3 needs the embed extra: python -m pip install -e .[embed]  "
                             f"({exc.__class__.__name__}: {exc})") from exc
        self.max_length = max_length
        self.batch_size = batch_size
        self.model = BGEM3FlagModel(model_path or self.name, use_fp16=torch.cuda.is_available())

    def embed(self, texts: list[str]) -> list[Vectors]:
        res = self.model.encode(texts, batch_size=self.batch_size, max_length=self.max_length,
                                return_dense=True, return_sparse=True, return_colbert_vecs=False)
        out = []
        for dense, weights in zip(res["dense_vecs"], res["lexical_weights"]):
            by_index = {int(k): float(v) for k, v in weights.items()}
            indices = sorted(by_index)
            out.append(Vectors([float(x) for x in dense], indices, [by_index[i] for i in indices]))
        return out
