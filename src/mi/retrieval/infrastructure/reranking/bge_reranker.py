"""BAAI/bge-reranker-v2-m3: one score for a question and a passage read together, in Vietnamese as in English.

It comes with the embed extra (torch, transformers). The model (about 2.3 GB) is downloaded from Hugging Face on first
use. It runs on the GPU in half precision when torch sees CUDA, otherwise on the CPU, where it is slow."""
from __future__ import annotations

from collections.abc import Sequence
from threading import Lock

MODEL = "BAAI/bge-reranker-v2-m3"
MAX_TOKENS = 1024                     # what its makers trained it with
AT_ONCE = 8


class BgeReranker:
    def __init__(self, model: str = MODEL):
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError as exc:
            raise SystemExit(f"The reranker needs the embed extra: python -m pip install -e .[embed]  ({exc})") from exc
        self._torch = torch
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._tokenizer = AutoTokenizer.from_pretrained(model)
        loaded = AutoModelForSequenceClassification.from_pretrained(model).eval()
        self._model = (loaded.half() if self._device == "cuda" else loaded).to(self._device)
        self._one_at_a_time = Lock()                   # the tokenizer fails when two threads use it

    def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        found: list[float] = []
        with self._one_at_a_time, self._torch.no_grad():
            for start in range(0, len(passages), AT_ONCE):
                some = list(passages[start:start + AT_ONCE])
                inputs = self._tokenizer([question] * len(some), some, padding=True, truncation="only_second",
                                         max_length=MAX_TOKENS, return_tensors="pt").to(self._device)
                found += self._model(**inputs).logits.view(-1).float().tolist()
        return found
