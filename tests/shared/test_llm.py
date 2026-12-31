"""Which model plays which role, and one call to a made-up server."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from mi.shared.infrastructure.llm.chat import complete
from mi.shared.infrastructure.llm.roles import DEFAULT_MODELS, ROLES, LLMConfigError, settings_for


class LLMSettingsTest(unittest.TestCase):
    def test_default_is_nim(self):
        s = settings_for("agent", {})
        self.assertEqual((s.provider, s.model, s.api_key_env), ("nim", DEFAULT_MODELS["nim"]["agent"], "NVIDIA_API_KEY"))
        self.assertEqual(s.base_url, "https://integrate.api.nvidia.com/v1")

    def test_switch_all_roles_to_claude(self):
        env = {"MI_LLM_PROVIDER": "anthropic"}
        got = {s.role: (s.provider, s.model, s.base_url) for s in (settings_for(r, env) for r in ROLES)}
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

    def test_ollama_needs_no_key(self):
        s = settings_for("agent", {"MI_LLM_PROVIDER": "ollama"})
        self.assertEqual((s.provider, s.model, s.base_url),
                         ("ollama", DEFAULT_MODELS["ollama"]["agent"], "http://localhost:11434/v1"))
        self.assertTrue(s.api_key)
        env = {"MI_LLM_PROVIDER": "ollama", "MI_JUDGE_PROVIDER": "nim", "OLLAMA_WORKER_MODEL": "qwen3.5:9b"}
        self.assertEqual([(r.provider, r.model) for r in (settings_for(role, env) for role in ROLES)][1:],
                         [("ollama", "qwen3.5:9b"), ("nim", DEFAULT_MODELS["nim"]["judge"])])

    def test_openai_needs_its_own_key(self):
        s = settings_for("worker", {"MI_LLM_PROVIDER": "openai", "NVIDIA_API_KEY": "nim-key"})
        self.assertEqual((s.model, s.base_url), (DEFAULT_MODELS["openai"]["worker"], "https://api.openai.com/v1"))
        with self.assertRaisesRegex(LLMConfigError, "OPENAI_API_KEY"):
            complete(s, "x")

    def test_openai_gets_the_new_name_of_the_token_limit(self):
        seen = self._ask({"MI_AGENT_PROVIDER": "openai", "OPENAI_API_KEY": "k"}, "OPENAI_BASE_URL")
        self.assertIn("max_completion_tokens", seen["body"])
        self.assertNotIn("max_tokens", seen["body"])

    def test_ollama_call(self):
        seen = self._ask({"MI_AGENT_PROVIDER": "ollama", "OLLAMA_AGENT_MODEL": "m:1b"}, "OLLAMA_BASE_URL")
        self.assertEqual((seen["path"], seen["body"]["model"]), ("/v1/chat/completions", "m:1b"))
        self.assertIn("max_tokens", seen["body"])

    def _ask(self, env, address):
        """What a made-up server at the address gets when the agent model is asked."""
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen["path"] = self.path
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                out = json.dumps({"choices": [{"message": {"content": "Hà Nội"}}]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        env = {**env, address: f"http://127.0.0.1:{srv.server_port}/v1/"}
        try:
            self.assertEqual(complete(settings_for("agent", env), "x"), "Hà Nội")
        finally:
            srv.shutdown()
            srv.server_close()
        return seen

    def test_missing_key_is_named(self):
        with self.assertRaisesRegex(LLMConfigError, "NVIDIA_API_KEY"):
            complete(settings_for("agent", {}), "x")
        self.assertNotIn("secret", repr(settings_for("agent", {"NVIDIA_API_KEY": "secret"})))

    def test_bad_values_refused(self):
        with self.assertRaises(LLMConfigError):
            settings_for("agent", {"MI_LLM_PROVIDER": "gemini"})
        with self.assertRaises(LLMConfigError):
            settings_for("planner", {})


if __name__ == "__main__":
    unittest.main()
