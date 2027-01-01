"""Which code a run was made with."""
from __future__ import annotations

import subprocess

from mi.entrypoints.settings import REPO_ROOT


def code_version() -> str | None:
    """The commit a run was made with."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 - a fixed command
                              capture_output=True, text=True, timeout=5, cwd=REPO_ROOT).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None
