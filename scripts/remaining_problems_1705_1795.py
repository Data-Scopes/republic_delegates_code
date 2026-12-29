# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate"]
# ///
"""Remaining problems in a 1705–1795 build: error types, counted in rows, persons and person+form,
and what can be recovered automatically. Read-only.

Inputs: the build's ``attendance_long_1705_1795_<DATE>.parquet`` (src_row, KEY, lowerpattern, delegate_id),
its rebuild trace and layer table (``1705_1795/audit/<DATE>/``), the Delegate QA person table
(``uq_delegates_baked_*.parquet``: RAA years, first/last office) and the cluster problem list
(``cluster_misassigned_with_replacements.csv``).

Life per person (final id): the person table the app uses, i.e. uq with ``delegate_edits.json`` applied
(edited fields win; ids only in the edits are added; fix 2026-12-22, before that the edits were ignored);
then the bake's own person columns for the ids in the build (they are joined by the final id since fault 9
was fixed), with gaps filled from uq + edits where both name the same person. Where birth/death are missing the hypothetical life: birth = first office − 34 (− 44 for an SG
member, abbrd ``sg`` or ``gedeputeerde``), death = last office + 22 (the project's rule).

Written forms are cleaned before grouping and voting (``clean_form``): the text before "praeside", the
1795 forms of address "(den) burger" (the SG's style after the revolution: a title, not a parse fault),
"praesentibus" glued to a name, and bare numbers are left out. The source text stays in ``form_raw``.

Error types (a row gets the first that applies):
  dead          the sitting is after the RAA death year
  under_18      the sitting is before the RAA birth year + 18
  hyp_outside   no RAA dates; the sitting is outside the hypothetical life
  no_life       no dates and no offices: cannot be checked (republic_add_* persons mostly)
Plus, independent of life and shown only (rough, not in the totals): ``surname_absent``: no surname
word (≥4 letters, particles removed) of the person is in the written form.

Recoverable automatically (proposals, nothing is applied):
  cluster_scope  the row was moved by a cluster_bulk entry although its form is not the offending form;
                 withdrawing the entry gives back the id below it; counted when that id is alive and adult
  vote           the same written form within ±2 years: ≥5 rows and ≥60% agree on one person who is alive
                 and adult at the sitting, and that person differs from the row's

Writes ``1705_1795/audit/<DATE>/remaining_problems.md`` and ``remaining_problems_rows.parquet``.

Run: ``uv run scripts/remaining_problems_1705_1795.py --date YYYYMMDD``
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
PARTICLES = {"van", "de", "der", "den", "het", "ten", "ter", "tot", "te", "la", "le", "du", "des", "d", "von", "zu"}
VOTE_MIN, VOTE_SHARE, VOTE_YEARS = 5, 0.6, 2


def fold(s) -> str:
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()


def surname_words(name) -> list[str]:
    sur = fold(name).split(",")[0]
    return [w for w in re.findall(r"[a-z]+", sur) if w not in PARTICLES and len(w) >= 4]


def clean_form(s) -> str:
    """The name part of a written form: letters only, without the day heading before "praeside", the 1795
    address "(den) burger", a glued "praesentibus" and numbers."""
    f = fold(s)
    if "praeside" in f:
        f = f.rsplit("praeside", 1)[1]
    f = re.split(r"vr[yi]j?heid", f)[-1]
    f = f.replace("praesentibus", " ")
    f = re.sub(r"\b(?:den\s+)?burger\b", " ", f)
    return " ".join(re.findall(r"[a-z]+", re.sub(r"\b\d+\b", " ", f)))


def persons_table(ws: Path) -> pd.DataFrame:
    """uq with delegate_edits.json applied (edited fields win, new ids added), as the app does."""
    uq_p = sorted(p for p in ws.glob("uq_delegates_baked_*.parquet") if re.fullmatch(r"uq_delegates_baked_\d{8}\.parquet", p.name))[-1]
    uq = pd.read_parquet(uq_p)
    uq["cons_id_str"] = uq["cons_id_str"].astype(str)
    uq = uq.drop_duplicates("cons_id_str").set_index("cons_id_str")
    ed_p = ws / "delegate_edits.json"
    if ed_p.exists():
        for pid, rec in json.loads(ed_p.read_text()).items():
            pid = str(pid)
            if pid not in uq.index:
                uq.loc[pid] = pd.Series(dtype=object)
            for k, v in rec.items():
                if k in uq.columns and k != "cons_id_str" and v is not None:
                    uq.at[pid, k] = v
    uq.attrs["source"] = uq_p.name + (" + delegate_edits.json" if ed_p.exists() else "")
    return uq.reset_index()


def sg_members(ws: Path) -> set[str]:
    a = ws / "abbrd.parquet"
    if not a.exists():
        return set()
    d = pd.read_parquet(a, columns=["id_persoon", "sg", "gedeputeerde"])
    return set(d.loc[d["sg"].fillna(False).astype(bool) | d["gedeputeerde"].fillna(False).astype(bool), "id_persoon"].astype(str))


def life_table(ws: Path, bake: pd.DataFrame | None = None) -> pd.DataFrame:
    uq = persons_table(ws)
    source = uq.attrs.get("source", "")
    p = pd.DataFrame({"pid": uq["cons_id_str"].astype(str), "fullname": uq["fullname"],
                      "born": pd.to_numeric(uq["geboortejaar"], errors="coerce"),
                      "died": pd.to_numeric(uq["overlijdensjaar"], errors="coerce"),
                      "first": pd.to_numeric(uq["minjaar"], errors="coerce"),
                      "last": pd.to_numeric(uq["maxjaar"], errors="coerce")}).drop_duplicates("pid")
    if bake is not None:   # the build's own person columns win for the ids in it
        bk = bake.drop_duplicates("delegate_id").set_index("delegate_id")
        own = pd.DataFrame({"fullname": bk["fullname"],
                            "born": pd.to_numeric(bk["geboortejaar"], errors="coerce"),
                            "died": pd.to_numeric(bk["overlijdensjaar"], errors="coerce"),
                            "first": pd.to_numeric(bk["minjaar"], errors="coerce"),
                            "last": pd.to_numeric(bk["maxjaar"], errors="coerce")})
        own = own[own["fullname"].notna()]
        # build values first; gaps filled from uq + edits only where both name the same person: some
        # republic_add_* ids name another person in uq than in the build (republic_add_13 is Quint in uq,
        # Lambrechtsen in the build; found 2026-12-22): those keep the build's values, gaps and all
        base = p.set_index("pid")
        same = [i for i in own.index if i in base.index and surname_words(own.at[i, "fullname"])[:1]
                == surname_words(base.at[i, "fullname"])[:1]]
        p = pd.concat([own.loc[same].combine_first(base.loc[same]), own.drop(index=same),
                       base.drop(index=[i for i in base.index if i in own.index])]).rename_axis("pid").reset_index()
    sg = sg_members(ws)
    p["hyp_born"] = p["first"] - [44 if i in sg else 34 for i in p["pid"]]
    p["hyp_died"] = p["last"] + 22
    p.attrs["source"] = source + (" + the build's person columns" if bake is not None else "")
    return p


def classify(df: pd.DataFrame) -> pd.Series:
    y = df["j"]
    dead = df["died"].notna() & (y > df["died"])
    young = df["born"].notna() & (y < df["born"] + 18)
    no_raa = df["born"].isna() & df["died"].isna()
    hyp = no_raa & df["hyp_born"].notna() & ((y < df["hyp_born"] + 18) | (y > df["hyp_died"]))
    nolife = no_raa & df["hyp_born"].isna()
    out = pd.Series("ok", index=df.index)
    out[nolife] = "no_life"
    out[hyp] = "hyp_outside"
    out[young] = "under_18"
    out[dead] = "dead"
    return out


def is_person(pid) -> bool:
    """A real person id: an RAA number or an added delegate (not -1, -20, ``Selected: …``)."""
    s = str(pid)
    return s.isdigit() or s.startswith("republic_add_")


def fits(life: pd.DataFrame, pid, year) -> bool:
    if not is_person(pid) or pid not in life.index:
        return False
    r = life.loc[pid]
    if pd.notna(r.died) and year > r.died:
        return False
    if pd.notna(r.born) and year < r.born + 18:
        return False
    if pd.isna(r.born) and pd.isna(r.died):
        if pd.isna(r.hyp_born):
            return False
        return bool(r.hyp_born + 18 <= year <= r.hyp_died)
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--ws", type=Path, default=WS)
    a = ap.parse_args(argv)
    audit = ROOT / "1705_1795/audit" / a.date
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{a.date}.parquet",
                        columns=["src_row", "j", "lowerpattern", "delegate_id", "fullname", "geboortejaar",
                                 "overlijdensjaar", "minjaar", "maxjaar"])
    tr = pd.read_parquet(audit / "bake_trace_fixed.parquet",
                         columns=["src_row", "remap_id", *["staged_corrections", "approved_corrections", "corrections"],
                                  "decided_by"])
    E = pd.read_csv(audit / "bake_layers_fixed.csv", dtype=str)
    life = life_table(a.ws, b)
    L = life.set_index("pid")

    x = b[["src_row", "j", "lowerpattern", "delegate_id"]].merge(tr, on="src_row", how="left")
    x["form_raw"] = x["lowerpattern"].map(lambda s: " ".join(re.findall(r"[a-z]+", fold(s))))
    x["form"] = x["lowerpattern"].map(clean_form)
    x["form_cleaned"] = x["form"] != x["form_raw"]
    x = x.merge(life.rename(columns={"pid": "delegate_id"}), on="delegate_id", how="left")
    x["type"] = classify(x)
    x["in_uq"] = x["delegate_id"].isin(set(life["pid"]))
    x["surname_absent"] = pd.Series([bool(ws) and not any(w[:4] in f for w in ws)
                                     for ws, f in zip(x["fullname"].map(surname_words), x["form"])], index=x.index)

    # which source decided each row
    dec = E[E["decides"] == "True"][["src_row", "source"]].copy()
    dec["src_row"] = dec["src_row"].astype(float).astype(int)
    x = x.merge(dec, on="src_row", how="left")
    x["source"] = x["source"].fillna("(source id)")

    # recovery 1: cluster_bulk out of scope -> id below the approved layer
    c = pd.read_csv(a.ws / "cluster_misassigned_with_replacements.csv", sep=None, engine="python",
                    encoding="utf-8-sig", dtype=str)
    c = c[c["cand_id"].notna()].copy()
    c["off"] = c["offending_pattern"].str.split(";").str[0].map(lambda s: " ".join(re.findall(r"[a-z]+", fold(s))))
    offs = c.groupby("cand_id")["off"].agg(lambda s: sorted(set(s)))
    cb = x["source"] == "cluster_bulk"
    in_scope = [any(f.startswith(o) for o in offs.get(pid, [])) for pid, f in zip(x["delegate_id"], x["form"])]
    x["cluster_out_of_scope"] = cb & ~pd.Series(in_scope, index=x.index)
    below = x["staged_corrections"].where(x["staged_corrections"].notna(), x["remap_id"])
    x["below_id"] = below
    x["recover_cluster"] = x["cluster_out_of_scope"] & pd.Series([fits(L, p, y) for p, y in zip(below, x["j"])],
                                                                  index=x.index)

    # recovery 2: vote by written form (±2 years) over rows that are themselves fine
    good = x[(x["type"] == "ok") & ~x["surname_absent"] & (x["form"] != "")]
    cnt = good.groupby(["form", "j", "delegate_id"]).size().rename("n").reset_index()
    years = range(int(x["j"].min()), int(x["j"].max()) + 1)
    votes = {}
    by_form_year = {k: g for k, g in cnt.groupby(["form", "j"])}
    for (form, y) in x.loc[x["type"] != "ok", ["form", "j"]].drop_duplicates().itertuples(index=False):
        parts = [by_form_year[(form, yy)] for yy in range(y - VOTE_YEARS, y + VOTE_YEARS + 1) if (form, yy) in by_form_year]
        if not parts:
            continue
        tally = pd.concat(parts).groupby("delegate_id")["n"].sum().sort_values(ascending=False, kind="stable")
        tot = int(tally.sum())
        top, n = tally.index[0], int(tally.iloc[0])
        if tot >= VOTE_MIN and n / tot >= VOTE_SHARE and fits(L, top, y):
            votes[(form, y)] = (top, n, tot)
    v = [votes.get((f, y), (None, None, None)) for f, y in zip(x["form"], x["j"])]
    x["vote_id"] = [t[0] for t in v]
    x["vote_n"] = pd.array([t[1] for t in v], dtype="Int64")
    x["vote_total"] = pd.array([t[2] for t in v], dtype="Int64")
    x["recover_vote"] = (x["type"] != "ok") & x["vote_id"].notna() & (x["vote_id"] != x["delegate_id"])

    x.to_parquet(audit / "remaining_problems_rows.parquet", index=False)

    def counts(m: pd.Series) -> dict:
        s = x[m]
        return {"rows": len(s), "persons": s["delegate_id"].nunique(),
                "person+form": len(s[["delegate_id", "form"]].drop_duplicates())}
    types = ["dead", "under_18", "hyp_outside", "no_life"]
    t1 = pd.DataFrame([{"type": t, **counts(x["type"] == t),
                        "auto: cluster": int((x["recover_cluster"] & (x["type"] == t)).sum()),
                        "auto: vote": int((x["recover_vote"] & (x["type"] == t)).sum())} for t in types]
                      + [{"type": "surname_absent (any life)", **counts(x["surname_absent"]),
                          "auto: cluster": int((x["recover_cluster"] & x["surname_absent"]).sum()),
                          "auto: vote": int((x["recover_vote"] & x["surname_absent"]).sum())}])
    bad = x["type"].isin(["dead", "under_18", "hyp_outside"])
    auto = x["recover_cluster"] | x["recover_vote"]
    t2 = (x[bad].groupby("source").agg(rows=("src_row", "size"), persons=("delegate_id", "nunique"))
          .join(x[bad & auto].groupby("source").size().rename("auto_recoverable_rows")).fillna(0).astype(int)
          .sort_values("rows", ascending=False))
    top = (x[bad].groupby(["delegate_id", "fullname", "type"]).size().rename("rows").reset_index()
           .sort_values(["rows", "delegate_id"], ascending=[False, True]).head(20))
    md = [f"# Remaining problems, build {a.date}", "",
          f"Rows {len(x):,}; persons {x['delegate_id'].nunique():,}. Life years: `{life.attrs['source']}` "
          "(RAA; hypothetical life where RAA has none). Read-only; nothing applied.", "",
          "## Persons not in the unique delegates file", "",
          f"{x.loc[~x['in_uq'], 'delegate_id'].nunique():,} persons, {int((~x['in_uq']).sum()):,} rows: "
          + ", ".join(f"{k} {v:,}" for k, v in x.loc[~x['in_uq'], 'delegate_id'].value_counts().head(12).items()), "",
          "## By type", "", t1.to_markdown(index=False), "",
          "`surname_absent` is rough (spelling variants such as noey/Noeij and lordship names count as absent); "
          "it is shown, not counted below.", "",
          f"Problem rows (dead, under 18, or outside the hypothetical life): "
          f"**{int(bad.sum()):,}** rows, {x.loc[bad, 'delegate_id'].nunique():,} persons, "
          f"{len(x.loc[bad, ['delegate_id', 'form']].drop_duplicates()):,} person+form. "
          f"Automatically recoverable: **{int((bad & auto).sum()):,}** rows "
          f"(cluster withdrawal {int((bad & x['recover_cluster']).sum()):,}, vote {int((bad & x['recover_vote']).sum()):,}, "
          f"both {int((bad & x['recover_cluster'] & x['recover_vote']).sum()):,}).", "",
          "## By the step that decided the row", "", t2.to_markdown(), "",
          f"cluster_bulk rows out of scope (form is not the offending form): {int(x['cluster_out_of_scope'].sum()):,}.", "",
          "## Largest (person, type)", "", top.to_markdown(index=False), ""]
    (audit / "remaining_problems.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
