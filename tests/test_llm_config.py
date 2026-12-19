"""Settings tests for mi.llm; no network. Run: python -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mi.llm import DEFAULT_MODELS, LLMConfigError, all_settings, settings_for  # noqa: E402


class LLMSettingsTest(unittest.TestCase):
    def test_default_is_nim(self):
        s = settings_for("agent", {})
        self.assertEqual((s.provider, s.model, s.api_key_env), ("nim", DEFAULT_MODELS["nim"]["agent"], "NVIDIA_API_KEY"))
        self.assertEqual(s.base_url, "https://integrate.api.nvidia.com/v1")

    def test_switch_all_roles_to_claude(self):
        env = {"MI_LLM_PROVIDER": "anthropic"}
        got = {s.role: (s.provider, s.model, s.base_url) for s in all_settings(env)}
        self.assertEqual(got["agent"], ("anthropic", "claude-opus-5-5", None))
        self.assertEqual(got["worker"], ("anthropic", "claude-sonnet-5-5", None))

    def test_one_role_on_another_provider(self):
        env = {"MI_LLM_PROVIDER": "nim", "MI_JUDGE_PROVIDER": "anthropic"}
        self.assertEqual(settings_for("judge", env).provider, "anthropic")
        self.assertEqual(settings_for("agent", env).provider, "nim")

    def test_model_from_env_and_blank_falls_back(self):
        env = {"NIM_AGENT_MODEL": "meta/llama-3.3-70b-instruct", "NIM_WORKER_MODEL": "  ", "NIM_BASE_URL": "http://x/v1/"}
        self.assertEqual(settings_for("agent", env).model, "meta/llama-3.3-70b-instruct")
        self.assertEqual(settings_for("worker", env).model, DEFAULT_MODELS["nim"]["worker"])
        self.assertEqual(settings_for("agent", env).base_url, "http://x/v1")

    def test_bad_values_refused(self):
        with self.assertRaises(LLMConfigError):
            settings_for("agent", {"MI_LLM_PROVIDER": "openai"})
        with self.assertRaises(LLMConfigError):
            settings_for("planner", {})


if __name__ == "__main__":
    unittest.main()
