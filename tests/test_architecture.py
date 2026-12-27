"""Rules of docs/architecture.md that import-linter cannot see."""
import ast
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "mi"
SQL = re.compile(r"^\s*(SELECT\s.+\sFROM|WITH\s.+\sAS\s*\(|INSERT\s+INTO|UPDATE\s.+\sSET|DELETE\s+FROM)\s", re.S)
VAGUE = {"utils", "util", "helpers", "helper", "common", "misc", "manager", "base"}
MAX_LINES = 300
LONGER = {"data_pipeline/infrastructure/sources/customs.py": 509}      # to be split; lower the number, never raise it


def modules():
    for path in sorted(SRC.rglob("*.py")):
        yield path.relative_to(SRC).as_posix(), path.read_text(encoding="utf-8")


def found(hit, *, except_in):
    """Files whose path does not contain except_in, with a node that hit() accepts, as "file:line"."""
    return [f"{name}:{node.lineno}" for name, text in modules() if except_in not in name
            for node in ast.walk(ast.parse(text)) if hit(node)]


class ArchitectureTest(unittest.TestCase):
    def test_only_settings_reads_the_environment(self):
        def reads_env(node):
            return isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv")
        self.assertEqual(found(reads_env, except_in="entrypoints/settings.py"), [])

    def test_sql_is_only_in_the_postgres_adapters(self):
        def is_sql(node):
            return isinstance(node, ast.Constant) and isinstance(node.value, str) and bool(SQL.match(node.value))
        self.assertEqual(found(is_sql, except_in="/infrastructure/postgres/"), [])

    def test_ports_are_only_in_the_application_layer(self):
        def is_port(node):
            return isinstance(node, ast.ClassDef) and any(getattr(b, "id", None) == "Protocol" for b in node.bases)
        self.assertEqual(found(is_port, except_in="/application/ports"), [])

    def test_modules_have_a_real_name(self):
        self.assertEqual([name for name, _ in modules() if VAGUE & set(name.removesuffix(".py").split("/"))], [])

    def test_modules_stay_short_enough_to_review(self):
        lines = {name: len(text.splitlines()) for name, text in modules()}
        self.assertEqual({n: c for n, c in lines.items() if c > LONGER.get(n, MAX_LINES)}, {})


if __name__ == "__main__":
    unittest.main()
