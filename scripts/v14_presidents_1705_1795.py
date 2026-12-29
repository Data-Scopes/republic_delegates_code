#!/usr/bin/env python3
"""The president of each sitting 1705–1795 as v14 reads it: the PRAESIDE line of the presence block.

republic-segmentation v14 (input ``v14_1705_1795``: lines and sessions of inventories 3760–3860, unpacked from
``republic_segmentation_v14_NL-HaNA_1.01.02.tar.gz``) types the sitting's opening and presence block
(``session_opening``, ``attendance_list``). The presence block reads "PRAESIDE, Den Heere Velters. PRAESENTIBUS,
De Heeren ...". Per sitting this script takes the text between the PRAESIDE word and PRAESENTIBUS (or the end of
the block), drops "Den Heere", and writes one row per sitting: ``date, session_id, date_flag, praeside_raw,
name``. v14 is a second opinion, not the truth (its dates carry ``date_flag``; the release builder uses only
``agree``); the name is text, linked to a man by the release builder (step 3e).

Writes ``1705_1795/sources/v14_praeside_1705_1795.csv`` (user, 2026-12-29: "build it on v14 for 1.2.0").
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "1705_1795/sources/v14_praeside_1705_1795.csv"
PRAESIDE = re.compile(r"(?i)\bpr[ae]{1,2}s[iy]d[ei]\b[\s,.:;]*(.{0,80}?)(?=\bpr[ae]{1,2}s[ea]nt|\bpraesentib|$)")
HEERE = re.compile(r"(?i)^(den|de)\s+(heere?n?|heer)\s+")


def praeside(block: str) -> str | None:
    """The text after PRAESIDE in a presence block, or None."""
    m = PRAESIDE.search(block)
    return m.group(1).strip() if m else None


def clean(raw: str | None) -> str | None:
    """'Den Heere van Brantsen- burg.' -> 'van Brantsenburg' (line-break hyphens joined)."""
    if not raw:
        return None
    s = re.sub(r"(\w)-\s+(\w)", r"\1\2", raw)
    s = HEERE.sub("", s).strip(" .,;:")
    return re.sub(r"\s+", " ", s) or None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--v14", type=Path, default=local_path("v14_1705_1795"))
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    sess = pd.concat([pq.read_table(f, columns=["session_id", "date", "date_flag"]).to_pandas()
                      for f in sorted(a.v14.glob("sessions/inv=*/*.parquet"))])
    rows = []
    for f in sorted(a.v14.glob("lines/inv=*/*.parquet")):
        lines = pq.read_table(f, columns=["session_id", "unit_type", "text", "seq"]).to_pandas()
        lines = lines[lines.unit_type.isin(["attendance_list", "session_opening"])].sort_values("seq")
        for sid, g in lines.groupby("session_id", sort=False):
            raw = praeside(" ".join(t for t in g.text.tolist() if isinstance(t, str)))
            if raw is not None:
                rows.append((sid, raw, clean(raw)))
    df = pd.DataFrame(rows, columns=["session_id", "praeside_raw", "name"]).merge(sess, on="session_id", how="left")
    df = df[df.date.between("1705-01-01", "1795-12-31")].sort_values(["date", "session_id"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    df[["date", "session_id", "date_flag", "praeside_raw", "name"]].to_csv(a.out, index=False)
    src = a.v14.parent / "SOURCE_SHA256.txt"   # checksum of the archive the tables were unpacked from
    meta = {"source": "republic-segmentation v14 (block 22.2), NL-HaNA 1.01.02, inventories 3760-3860",
            "archive_sha256": src.read_text().split()[0] if src.exists() else None,
            "archive": src.read_text().split()[1] if src.exists() else None,
            "tables": ["lines", "sessions"], "script": "scripts/v14_presidents_1705_1795.py",
            "rows": int(len(df)), "days_with_name": int(df[df.name.notna()].date.nunique())}
    a.out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"{len(df)} sittings with a PRAESIDE line, {df[df.name.notna()].date.nunique()} days with a name; "
          f"date_flag {df.date_flag.value_counts().to_dict()} -> {a.out}")


if __name__ == "__main__":
    main()
