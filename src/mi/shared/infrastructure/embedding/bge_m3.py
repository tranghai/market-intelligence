"""BAAI/bge-m3 through FlagEmbedding: dense (1024, normalised) and sparse (lexical weights) vectors, matching the
two named vectors of the Qdrant collection.

Install it with `pip install -e .[embed]`; it brings torch. The model (about 2.3 GB) is downloaded from Hugging
Face on first use. It runs on the GPU in fp16 when torch sees CUDA, otherwise on the CPU."""
from __future__ import annotations

from threading import Lock

from mi.shared.application.ports.embedding import Vectors


class BgeM3Embedder:
    name = "BAAI/bge-m3"

    def __init__(self, model_path: str | None = None, max_length: int = 1024, batch_size: int = 16) -> None:
        try:
            import torch
            from FlagEmbedding import BGEM3FlagModel
            from transformers.utils import logging
        except ImportError as exc:
            raise SystemExit("BGE-M3 needs the embed extra: python -m pip install -e .[embed]  "
                             f"({exc.__class__.__name__}: {exc})") from exc
        self.max_length = max_length
        self.batch_size = batch_size
        folder = model_path or _downloaded(self.name)
        if folder:
            logging.disable_progress_bar()             # seconds, not minutes, once the model is here
        self._one_at_a_time = Lock()                   # the tokenizer fails when two threads use it
        self.model = BGEM3FlagModel(folder or self.name, use_fp16=torch.cuda.is_available())

    def embed(self, texts: list[str]) -> list[Vectors]:
        with self._one_at_a_time:
            res = self.model.encode(texts, batch_size=self.batch_size, max_length=self.max_length,
                                    return_dense=True, return_sparse=True, return_colbert_vecs=False)
        out = []
        for dense, weights in zip(res["dense_vecs"], res["lexical_weights"]):
            by_index = {int(k): float(v) for k, v in weights.items()}
            indices = sorted(by_index)
            out.append(Vectors([float(x) for x in dense], indices, [by_index[i] for i in indices]))
        return out


def _downloaded(name: str) -> str | None:
    """The folder of a model that is complete in the local cache. Loading it from there needs no internet."""
    from huggingface_hub import snapshot_download, try_to_load_from_cache
    needed = ("pytorch_model.bin", "sparse_linear.pt", "tokenizer.json")
    if not all(isinstance(try_to_load_from_cache(name, file), str) for file in needed):
        return None
    return snapshot_download(name, local_files_only=True)
