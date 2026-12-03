"""Ensure parent workspace root is importable when running `pytest tideproof_ai_engine/tests` directly."""

from __future__ import annotations

import sys
from pathlib import Path

WORKSPACE_ROOT = str(Path(__file__).resolve().parents[1])
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
