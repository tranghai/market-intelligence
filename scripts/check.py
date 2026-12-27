"""Every check a change must pass before a commit; CI runs the same one.

  python -m pip install -e ".[dev]"     # once
  python scripts/check.py               # all of them
  python scripts/check.py --no-tests    # without the tests

The integration tests run only when PGDATABASE names a scratch database: they write made-up numbers."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LINT_IMPORTS = "from importlinter.cli import lint_imports_command; lint_imports_command()"     # it has no -m form
CHECKS = {
    "Kiểu viết, bảo mật, code thừa (ruff)": ["-m", "ruff", "check", "."],
    "Các tầng (import-linter)": ["-c", LINT_IMPORTS, "--no-cache"],
    "Code không ai dùng (vulture)": ["-m", "vulture"],
}
TESTS = {"Test": ["-m", "unittest", "discover", "-s", "tests"]}


def main(argv: list[str]) -> int:
    failed = []
    for name, arguments in (CHECKS if "--no-tests" in argv else CHECKS | TESTS).items():
        done = subprocess.run([sys.executable, *arguments], cwd=REPO_ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        print(f"{'ĐẠT ' if done.returncode == 0 else 'LỖI '} {name}")
        if done.returncode:
            failed.append(name)
            print(done.stdout + done.stderr)
    print("Tất cả đạt." if not failed else f"Còn {len(failed)} phép kiểm lỗi.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
