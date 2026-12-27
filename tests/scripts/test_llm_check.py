"""Filter tests for scripts/llm_check.py --probe; no network."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("llm_check", Path(__file__).resolve().parents[2] / "scripts" / "llm_check.py")
llm_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(llm_check)


class ProbeFilterTest(unittest.TestCase):
    def test_chat_models_kept(self):
        for m in ["meta/llama-3.3-70b-instruct", "qwen/qwen3-next-80b-a3b-instruct", "nvidia/nemotron-3-super-120b-a12b",
                  "deepseek-ai/deepseek-v4-pro", "mistralai/mistral-nemotron"]:
            self.assertTrue(llm_check.is_chat_model(m), m)

    def test_other_models_dropped(self):
        for m in ["nvidia/nv-embedqa-e5-v5", "nvidia/llama-3.2-nv-rerankqa-1b-v2", "meta/llama-guard-4-12b",
                  "nvidia/llama-3.1-nemoguard-8b-content-safety", "qwen/qwen2.5-vl-72b-instruct", "baai/bge-m3",
                  "black-forest-labs/flux.1-dev", "nvidia/nemotron-parse"]:
            self.assertFalse(llm_check.is_chat_model(m), m)

    def test_short_ollama_context_is_reported(self):
        ps = {"models": [{"name": "a:4b", "context_length": 4096}, {"name": "b:4b", "context_length": 32768},
                         {"name": "other", "context_length": 2048}]}
        notes = llm_check.ollama_context_note(ps, {"a:4b", "b:4b"})
        self.assertEqual(len(notes), 1)
        self.assertIn("a:4b", notes[0])

    def test_skills_are_judged_by_what_came_back(self):
        call = {"content": None, "tool_calls": [{"function": {"arguments": '{"capital": "Hà Nội"}'}}]}
        self.assertTrue(llm_check.has_skill({"content": '{"capital": "Hà Nội"}'}, "JSON schema"))
        self.assertFalse(llm_check.has_skill({"content": "Hà Nội"}, "JSON schema"))
        self.assertTrue(llm_check.has_skill(call, "tool call"))
        self.assertFalse(llm_check.has_skill({"content": '{"capital": "Hà Nội"}'}, "tool call"))


if __name__ == "__main__":
    unittest.main()
