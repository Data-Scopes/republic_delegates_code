#!/usr/bin/env python3
"""Manual decisions of 2026-12-29: Fockink a man on his own, Boreel and Huyghens as Holland's gecommitteerde raden.

User: "fockink should be a man on itself, rest looks good" (the rest: the Boreel move). Evidence per move:
- id 16216 (Jacob Joan Fockink) keeps only his own forms (fock…/foek…); the other forms on it move:
  - "citters" forms: before 1777 to 15995 Wilhem van Citters (SG 1766–67, born 1723), from 1777 to 16702 Willem
    van Citters (SG 1777–95);
  - "perre" forms to 15996 Johan Adriaan van de Perre (SG 1768–79);
  - "otters" (1793) to 17405 Oswald Otters (the only Otters alive; RAA term 1786–87, so outside it: weak);
  - "huyghens"/"heyghens" by the terms below.
- "huyghens" forms (on 16216 and on 13639 Verboom): Holland's gecommitteerde raden attended the SG (resolution
  1730-05-05); admissions 1765-05-01 ("Slicher, Tedinck van Berkhout en Huygens", for Amsterdam) and 1771-05-01
  ("Huygens, Hubrecht en Geelvinck", for Haarlem). Rows 1765-05-01..1768-04-30 to 19955 Willem Huyghens (GR
  1765-05-01..1768-04-30, vroedschap Amsterdam); rows 1771-05-01..1774-04-30 to 13581 Joost Huyghens (GR
  1771-05-01..1774-04-30, vroedschap Haarlem).
- "boreel" rows 1734-05-06..1737-04-26 on 15767 Johan de Mauregnault (raadsheer Hof van Holland, no SG term) to
  19953 Balthasar Boreel (GR Zuiderkwartier 1734-05-01..1737-04-30; resolution 1736-05-01 "De Heer Boreel, een van
  de Heeren Gecommitteerde Raaden van Holland"). Not Borssele: he died 1735-03-05.

Writes ``corrections.json`` (source ``manual``; from_id kept from an existing entry) after a backup, and the log
``1705_1795/corrections/manual_fockink_boreel_20261229.csv``. ``--dry-run`` only counts.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
TODAY = "2026-12-29"
HUYGHENS = False   # set by --huyghens
ONLY_HUYGHENS = False   # set by --only-huyghens
NAMES = {"15995": "Citters, Wilhem van", "16702": "Citters, Willem van", "15996": "Perre, Johan Adriaan van de",
         "17405": "Otters, Oswald", "19955": "Huyghens, Willem", "13581": "Huyghens, Joost",
         "19953": "Boreel, Balthasar"}


def target(form: str, date: pd.Timestamp, linked: str) -> tuple[str, str] | None:
    f = form.lower()
    if ONLY_HUYGHENS and not re.search(r"^(huyg|heyg)", f):
        return None
    if linked == "16216" and re.search(r"^(fock|foek|fork)", f):
        return None
    if re.search(r"^(huyg|heyg)", f) and linked in ("16216", "13639"):
        if not HUYGHENS:
            return None   # held at first (user: "huygens may have been secretary"); moved later the same day
        if pd.Timestamp("1765-05-01") <= date <= pd.Timestamp("1768-04-30"):
            return "19955", "GR Holland 1765-05-01..1768-04-30, admitted 1765-05-01 for Amsterdam"
        if pd.Timestamp("1771-05-01") <= date <= pd.Timestamp("1774-04-30"):
            return "13581", "GR Holland 1771-05-01..1774-04-30, admitted 1771-05-01 for Haarlem"
        return None
    if linked == "15767" and f == "boreel" and pd.Timestamp("1734-05-01") <= date <= pd.Timestamp("1737-04-30"):
        return "19953", "GR Zuiderkwartier 1734-05-01..1737-04-30; resolution 1736-05-01; not Borssele (d. 1735-03-05)"
    if linked != "16216":
        return None
    if re.search(r"c\w*t\w*ers|citt|citers|ci ters|ctters|cilters|catters|ceters", f):
        return ("15995", "Citters before 1777: Wilhem (SG 1766–67)") if date.year < 1777 else \
               ("16702", "Citters from 1777: Willem (SG 1777–95)")
    if "perre" in f:
        return "15996", "van de Perre, SG 1768–79"
    if "otters" in f:
        return "17405", "only Otters alive; RAA term 1786–87, outside it (weak)"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--huyghens", action="store_true", help="also move the huyghens rows (held for the user)")
    ap.add_argument("--only-huyghens", action="store_true",
                    help="move only the huyghens rows (user 2026-12-29); own backup and log")
    args = ap.parse_args()
    global HUYGHENS, ONLY_HUYGHENS
    HUYGHENS = args.huyghens or args.only_huyghens
    ONLY_HUYGHENS = args.only_huyghens
    tag = "huyghens" if ONLY_HUYGHENS else "fockink-boreel"
    B = pd.read_parquet(args.bake, columns=["src_row", "j", "m", "d", "delegate_id", "lowerpattern"])
    B["id"] = B.delegate_id.astype(str)
    B = B[B.id.isin(["16216", "13639", "15767"])].copy()
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
    cpath = WS / "corrections.json"
    corr = json.loads(cpath.read_text())
    log = []
    for x in B.itertuples():
        t = target(str(x.lowerpattern), x.date, x.id)
        if not t:
            continue
        k = str(int(x.src_row))
        old = corr.get(k)
        corr[k] = {"to_id": t[0], "from_id": (old or {}).get("from_id", x.id), "name": NAMES[t[0]],
                   "updated_at": f"{TODAY}T00:00:00", "source": "manual"}
        log.append({"src_row": k, "date": x.date.date().isoformat(), "written": x.lowerpattern, "from_id": x.id,
                    "to_id": t[0], "source": "manual",
                    "note": t[1] + "; user 2026-12-29" + (f"; replaces {old.get('source')} {old.get('to_id')}"
                                                          if old else "")})
    lg = pd.DataFrame(log)
    print(lg.groupby(["from_id", "to_id"]).size().to_string())
    left = B[B.id == "16216"]
    left = left[~left.src_row.astype(str).isin(lg.src_row)]
    print("left on 16216:", left.lowerpattern.astype(str).value_counts().to_dict())
    if args.dry_run:
        return
    bak = cpath.with_name(f"corrections.json.bak-before-{tag}-20261229")
    if not bak.exists():
        shutil.copy2(cpath, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    out = ROOT / f"1705_1795/corrections/manual_{tag.replace('-', '_')}_20261229.csv"
    lg.to_csv(out, index=False)
    print(f"written {cpath} (backup {bak.name}); log {out}")


if __name__ == "__main__":
    main()
