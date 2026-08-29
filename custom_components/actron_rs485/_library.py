from __future__ import annotations

import sys
from pathlib import Path


def ensure_local_library_path() -> None:
    """Make the sibling library importable while this project is a monorepo."""

    repo_root = Path(__file__).resolve().parents[2]
    library_src = repo_root / "actron-rs485-tcp" / "src"
    if library_src.exists():
        library_path = str(library_src)
        if library_path not in sys.path:
            sys.path.insert(0, library_path)
