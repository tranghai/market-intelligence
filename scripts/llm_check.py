"""Check the model settings in .env: prints each role's provider and model, then sends one short
question to each. Run from the repo root:  python scripts/llm_check.py
Draft by Claude, 2026-12-20. Reads .env itself, so nothing else needs to be set first."""
from __future__ import annotations

import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import os  # noqa: E402

from mi.llm import LLMConfigError, all_settings, complete  # noqa: E402


def load_dotenv(path: Path) -> None:
    """Plain KEY=VALUE lines; lines starting with # are skipped. Values already set win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    load_dotenv(ROOT / ".env")
    try:
        roles = all_settings()
    except LLMConfigError as exc:
        print(f"CONFIG ERROR: {exc}")
        return 2
    failed = 0
    for s in roles:
        print(f"{s.role:7} {s.provider:10} {s.model}")
    print()
    for s in roles:
        try:
            answer = complete(s.role, "Thủ đô của Việt Nam là gì? Trả lời một câu.", max_tokens=256)
            print(f"OK    {s.role:7} {answer.strip()[:80]!r}")
        except urllib.error.HTTPError as exc:
            failed += 1
            detail = exc.read().decode(errors="replace")[:200]
            print(f"FAIL  {s.role:7} HTTP {exc.code} for {s.model}: {detail}")
        except Exception as exc:  # report every role, then exit non-zero
            failed += 1
            print(f"FAIL  {s.role:7} {type(exc).__name__}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
