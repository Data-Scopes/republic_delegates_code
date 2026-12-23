"""Load trifecta-annotation's reusable Streamlit table editor by file path (same as republic_sittings/apps)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

TABLE_EDITOR = Path(__file__).resolve().parents[2] / "trifecta-annotation" / "trifecta_annotation" / "ui" / "table_editor.py"


def table_editor():
    if "trifecta_table_editor" in sys.modules:
        return sys.modules["trifecta_table_editor"]
    spec = importlib.util.spec_from_file_location("trifecta_table_editor", TABLE_EDITOR)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod