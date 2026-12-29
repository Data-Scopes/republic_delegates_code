#!/usr/bin/env python3
"""Count the recurring changes between a man's RAA name and the forms written for him in the attendance lists.

The RAA spelling is a modern, regularised choice (user, 2026-12-29); the lists write contemporary spellings and HTR
misreadings. For every (man, written form) pair in a bake, the RAA surname (``geslachtsnaam``, from
``raa_convert/extab.pkl``) is aligned with the surname part of the form (``lowerpattern`` without leading particles
and without "tot X"), character by character (difflib). Each change becomes a rule ``raa → written`` with the
character before as context ("ae → aa", "e → ee"; "^" = start of the name).
Particles are compared apart: RAA ``tussenvoegsel`` → the particles written before the surname.

Pairs whose surname parts are less than ``--min-sim`` alike are left out (another name, a lordship form, or a wrong
link) and counted. Counts per rule: written forms (pairs), men, rows, and the rate: pairs with the rule / pairs
whose RAA surname contains the left side, and rows per form: a spelling habit is written again and again (many rows
per form), an HTR misreading is a one-off (one or two rows per form). A rule is tagged ``htr`` when it is a known reading confusion (u/n/v,
rn/m, c/e, b/h, l/t, i/j, …), else ``spelling``; that tag is a guess to review, not a finding.

Run: ``uv run --with pandas --with pyarrow python scripts/spelling_rules_1705_1795.py --bake B --out-dir D``.
Writes ``spelling_rules.csv``, ``particle_rules.csv``, ``spelling_rule_examples.csv`` (never overwrites).
"""
from __future__ import annotations

import argparse
import difflib
import pickle
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import pandas as pd
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402

EXTAB = local_path("raa_extab")
PART = {"van", "de", "der", "den", "ten", "ter", "het", "vanden", "vander", "vande", "du", "la", "le", "d", "a",
        "in", "t", "s", "thoe", "toe", "op", "von", "des"}
HTR = {frozenset(x) for x in [("u", "n"), ("u", "v"), ("n", "v"), ("rn", "m"), ("m", "n"), ("c", "e"), ("b", "h"),
                              ("l", "t"), ("i", "j"), ("i", "l"), ("e", "o"), ("a", "o"), ("n", "ri"), ("ni", "m"),
                              ("in", "m"), ("ii", "u"), ("f", "s"), ("h", "k"), ("cl", "d"), ("a", "u"), ("r", "n"),
                              ("c", "t"), ("e", "a"), ("o", "c"), ("y", "v")]}


def low(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z ]", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def split_form(form: str) -> tuple[str, str]:
    """'van der capellen tot de marsch' → ('van der', 'capellen')."""
    toks = re.split(r"\s+(?:tot|toe|thoe|heere|heer)\s+", low(form))[0].split()
    i = 0
    while i < len(toks) - 1 and toks[i] in PART:
        i += 1
    return " ".join(toks[:i]), "".join(toks[i:])


def rules(a: str, b: str) -> list[tuple[str, str]]:
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if op == "replace":  # with the character before as context: "ae → aa", not "e → a"
            c = a[i1 - 1] if i1 > 0 else "^"
            out.append((c + a[i1:i2], c + b[j1:j2]) if c != "^" else ("^" + a[i1:i2], "^" + b[j1:j2]))
        else:  # insert or delete: carry the character before (or after, at the start) as context
            if i1 > 0:
                c = a[i1 - 1]
                out.append((c + a[i1:i2], c + b[j1:j2]))
            else:
                c = a[i2] if i2 < len(a) else ""
                out.append((a[i1:i2] + c, b[j1:j2] + c))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--min-sim", type=float, default=0.6)
    args = ap.parse_args()
    outs = [args.out_dir / n for n in ("spelling_rules.csv", "particle_rules.csv", "spelling_rule_examples.csv")]
    if any(p.exists() for p in outs):
        raise SystemExit("output exists: not overwritten")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    B = pd.read_parquet(args.bake, columns=["delegate_id", "lowerpattern"]).dropna()
    B = B[B.delegate_id.astype(str).str.fullmatch(r"\d+")]
    pairs = B.groupby([B.delegate_id.astype(int), B.lowerpattern.astype(str)]).size().rename("rows").reset_index()
    p = pickle.load(open(EXTAB, "rb"))["persoon"][["id", "tussenvoegsel", "geslachtsnaam"]]
    pairs = pairs.merge(p, left_on="delegate_id", right_on="id", how="inner")

    stat = defaultdict(lambda: {"pairs": 0, "rows": 0, "men": set(), "ex": []})
    part = defaultdict(lambda: {"pairs": 0, "rows": 0, "men": set()})
    raa_cores, skipped, used = [], 0, 0
    for r in pairs.itertuples():
        a = re.sub(r"\s+", "", low(r.geslachtsnaam))
        fp, b = split_form(r.lowerpattern)
        if not a or not b:
            continue
        if difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < args.min_sim:
            skipped += 1
            continue
        used += 1
        raa_cores.append(a)
        for k in set(rules(a, b)):
            s = stat[k]
            s["pairs"] += 1
            s["rows"] += r.rows
            s["men"].add(r.delegate_id)
            if len(s["ex"]) < 4:
                s["ex"].append(f"{r.geslachtsnaam} → {r.lowerpattern} ×{r.rows}")
        tp = low(r.tussenvoegsel)
        if tp != fp:
            q = part[(tp or "∅", fp or "∅")]
            q["pairs"] += 1
            q["rows"] += r.rows
            q["men"].add(r.delegate_id)

    rows = []
    for (x, y), s in stat.items():
        xx = x.lstrip("^")
        base = sum(1 for c in raa_cores if (c.startswith(xx) if x.startswith("^") else xx in c)) if xx else used
        rows.append({"raa": x, "written": y, "pairs": s["pairs"], "men": len(s["men"]), "rows": s["rows"],
                     "rows_per_form": round(s["rows"] / s["pairs"], 1),
                     "rate": round(s["pairs"] / base, 3) if base else None,
                     "tag": "htr" if frozenset((x[1:], y[1:])) in HTR or frozenset((x, y)) in HTR else "spelling",
                     "examples": " | ".join(s["ex"])})
    df = pd.DataFrame(rows).sort_values(["men", "pairs"], ascending=False)
    df.drop(columns="examples").to_csv(outs[0], index=False)
    pd.DataFrame([{"raa": k[0], "written": k[1], "pairs": v["pairs"], "men": len(v["men"]), "rows": v["rows"]}
                  for k, v in part.items()]).sort_values("men", ascending=False).to_csv(outs[1], index=False)
    df[["raa", "written", "men", "pairs", "examples"]].to_csv(outs[2], index=False)
    print(f"pairs {len(pairs)}; aligned {used}; left out (surname parts < {args.min_sim} alike) {skipped}")
    print(f"rules {len(df)}; written to {args.out_dir}")


if __name__ == "__main__":
    main()
