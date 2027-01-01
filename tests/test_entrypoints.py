"""Settings and the command line."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mi.entrypoints import bootstrap
from mi.entrypoints.cli import COMMANDS, main
from mi.entrypoints.settings import AGENTS_DIR, Settings
from mi.retrieval.application.tools import RetrievalTools
from mi.shared.infrastructure.llm.roles import ROLES


class SettingsTest(unittest.TestCase):
    def test_defaults_and_secrets(self):
        s = Settings.from_env({"MI_DB": "x", "COMTRADE_API_KEY": " k ", "MI_BUCKET_PREFIX": "p",
                               "MI_INGEST_DSN": "", "MINIO_ROOT_PASSWORD": "hidden"})
        self.assertEqual((s.ingest_dsn, s.gateway_dsn, s.raw_store.bucket, s.raw_store.endpoint),
                         ("dbname=x", None, "p-raw", "localhost:9000"))
        self.assertEqual((s.secret("env:COMTRADE_API_KEY"), s.secret("env:OTHER")), ("k", None))
        self.assertNotIn("hidden", repr(s))

    def test_dotenv_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"MI_DB": "set"}, clear=True):
            env = Path(t) / ".env"
            env.write_text('\ufeff# note\nMI_DB=file\nMI_QDRANT_COLLECTION="c"\n', encoding="utf-8")
            s = Settings.load(env)
            self.assertEqual((s.ingest_dsn, s.qdrant_collection), ("dbname=set", "c"))


class ManifestTest(unittest.TestCase):
    def test_every_manifest_belongs_to_an_agent_and_names_real_tools_and_models(self):
        names = {path.stem for path in AGENTS_DIR.iterdir()}
        self.assertEqual(names, {*bootstrap.AGENTS, "official_web", "report"})
        for manifest in map(bootstrap.agent_manifest, names):
            self.assertIn(manifest.model_role, ROLES)
            self.assertEqual([t for t in manifest.tools if not hasattr(RetrievalTools, t)], [], manifest.name)

    def test_only_the_web_agent_may_search_the_web(self):
        self.assertEqual([n for n in bootstrap.AGENTS if "search_web" in bootstrap.agent_manifest(n).tools], [])


class ModelsInTurnTest(unittest.TestCase):
    def turn(self, role, **env):
        return [(s.provider, s.model) for s in bootstrap.models_in_turn(Settings.from_env(env), role)]

    def test_the_model_of_env_comes_first_and_once(self):
        self.assertEqual(self.turn("agent", NIM_AGENT_MODEL="qwen/qwen4-35b-a3b"),
                         [("nim", "qwen/qwen4-35b-a3b"), ("nim", "nvidia/nemotron-3-ultra-550b-a55b")])

    def test_no_question_moves_to_another_provider(self):
        self.assertEqual(self.turn("worker", MI_LLM_PROVIDER="ollama", NVIDIA_API_KEY="k"), [("ollama", "qwen3.5:4b")])

    def test_the_judge_stays_the_same(self):
        self.assertEqual(len(self.turn("judge")), 1)


class CommandLineTest(unittest.TestCase):
    def test_every_command_has_help(self):
        for name in COMMANDS:
            out = io.StringIO()
            with self.assertRaises(SystemExit) as stop, contextlib.redirect_stdout(out):
                main([name, "--help"])
            self.assertEqual(stop.exception.code, 0, name)
            self.assertIn(f"python -m mi {name}", out.getvalue())

    def test_unknown_command_lists_them(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["nope"]), 2)
        self.assertIn("golden-check", out.getvalue())


if __name__ == "__main__":
    unittest.main()
