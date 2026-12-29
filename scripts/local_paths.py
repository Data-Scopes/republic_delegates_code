"""Where the inputs live that are not in this repository.

Each input has a name. Its path comes from, in this order:

1. the environment variable ``REPUBLIC_<NAME>`` (upper case), e.g. ``REPUBLIC_WORKSHEET=/data/worksheet``;
2. the ``[paths]`` table of ``local_paths.toml`` at the repository root (not tracked; copy
   ``local_paths.example.toml``);
3. the default: ``inputs/<default>`` inside the repository.

Nothing is checked here: a script that needs an input fails when it opens a path that is not there.
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "local_paths.toml"

# name: (default under inputs/, what it is)
INPUTS = {
    "worksheet": ("streamlit_worksheet", "the Delegate QA worksheet: occurrences, corrections, bake code"),
    "raa_extab": ("raa_convert/extab.pkl", "RAA extract: persons and careers (pickle of the RAA tables)"),
    "raa_abbrd": ("abbrd.parquet", "RAA extract: persons with abbreviated name keys"),
    "formulation_output": ("formulation/output", "admission resolutions (aanstelling_selected.parquet)"),
    "formulation": ("formulation", "the formulation project (name cues for admissions)"),
    "old_delegates": ("gedelegeerden", "old 18th-century delegate files (18thc_delegates.json and others)"),
    "rgp_registers": ("registers", "registers of the RGP volumes (from registers.zip)"),
    "rgp_books": ("resolutions", "the digitised RGP volumes"),
    "resolutions_flat": ("resolutions_flat.parquet", "the resolutions as one flat table (app links)"),
    "gnb_analysis": ("gnb_analysis", "the gnb_analysis project (identity maps)"),
    "edition_1626_1630": ("edition_1626_1630/consolidated", "the consolidated 1626–1630 edition files"),
    "resolutions_early": ("republic_resolutions_early/output", "output of republic_resolutions_early (RGP index)"),
    "v14_1705_1795": ("republic_segmentation_v14", "republic-segmentation v14, inventories 3760-3860: lines, paragraphs, "
                      "sessions (the PRAESIDE line of each sitting)"),
}


def _config() -> dict:
    if CONFIG.exists():
        return tomllib.loads(CONFIG.read_text(encoding="utf-8")).get("paths", {})
    return {}


def local_path(name: str) -> Path:
    """The path of input ``name`` (see the module docstring)."""
    if name not in INPUTS:
        raise KeyError(f"unknown input {name!r}; known: {', '.join(INPUTS)}")
    env = os.environ.get(f"REPUBLIC_{name.upper()}")
    if env:
        return Path(env).expanduser()
    conf = _config().get(name)
    if conf:
        return Path(conf).expanduser()
    return ROOT / "inputs" / INPUTS[name][0]


def portable(path) -> str:
    """A path as it may be written into a published file: relative to the repository, ``<name>/…`` inside a
    named input, else only the file name. Never this machine's absolute path."""
    p = Path(path).expanduser().absolute()
    if p.is_relative_to(ROOT):
        return str(p.relative_to(ROOT))
    for name in INPUTS:
        base = local_path(name).expanduser().absolute()
        if p == base:
            return f"<{name}>"
        if p.is_relative_to(base):
            return f"<{name}>/{p.relative_to(base)}"
    return p.name
