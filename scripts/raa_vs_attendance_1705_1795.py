#!/usr/bin/env python3
"""Discrepancies between the RAA and the States General delegates in the attendance, 1705–1795 or 1610–1630 (user, 2026-12-29:
"who are not in raa and vice versa"). Read-only.

Our side: the men in a bake, with the worksheet's ``corrections.json`` laid over it (decisions since the build).
1610–1630 (``--long-1610``): the consolidated attendance (RAA id in ``matched_id``), no corrections overlay.
RAA side: ``raa_convert/extab.pkl``; Frisian double ids taken to the 20000+ id (``add_raa_evidence.canonical``).

An SG term is an appointment as delegate (gedeputeerde, ordinary or extraordinary; representant; or without a
function): the griffier and other staff sat in the SG by office and are not named in the lists.
Each man in the attendance gets a class:
- ``not in RAA``: an added delegate (``republic_add_*``) or an id the RAA lacks;
- ``RAA, GR Holland only``: no SG term, but a term as gecommitteerde raad of Holland covering rows (they attended
  the SG since the resolution of 1730-05-05; the RAA does not record that as SG service);
- ``RAA, no SG term``: in the RAA, without an SG term or a covering GR term;
- ``RAA, SG term``: with the share of his rows inside an SG term (± ``--gap`` years): ``all``, ``most`` (≥ 50%),
  ``few`` (< 50%).
Each RAA man with an SG term overlapping the period and no rows in the attendance gets hints: men with the same
surname (rule likeness ≥ 0.85) who have rows within his term (a possible wrong link), and his admission in the
resolutions (formulation selection, ``admitted_names``), if found. When such a man has the same surname and first
given name, the hint is ``RAA double (same name)``: one man under two RAA ids (not caught by the Frisian mapping).

Run: ``uv run --with pandas --with pyarrow --with openpyxl python scripts/raa_vs_attendance_1705_1795.py --bake B
[--out review/raa_vs_attendance_1705_1795_<date>.xlsx]``. Never overwrites.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_raa_evidence as E  # noqa: E402
from name_likeness import likeness  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
FORM = local_path("formulation_output") / "aanstelling_selected.parquet"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, help="1705–1795: the bake")
    ap.add_argument("--long-1610", type=Path, help="1610–1630 instead: attendance_long_1610_1630_<version>.parquet "
                    "(RAA id in matched_id; no worksheet corrections)")
    ap.add_argument("--gap", type=int, default=3)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    lo, hi, tag = (1610, 1630, "1610_1630") if args.long_1610 else (1705, 1795, "1705_1795")
    args.out = args.out or ROOT / f"review/raa_vs_attendance_{tag}_{dt.date.today():%Y%m%d}.xlsx"
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: not overwritten")

    raa = E.Raa()
    if args.long_1610:
        L = pd.read_parquet(args.long_1610, columns=["unified_id", "matched_id", "NAAM", "PROV", "date"])
        mid = L.matched_id.fillna("").astype(str).str.strip()
        # no RAA match: the person's own G id (else all unmatched persons fall into one group)
        ids = mid.where(mid.str.fullmatch(r"\d+") | mid.str.startswith("republic_add"), L.unified_id.astype(str))
        B = pd.DataFrame({"id": ids, "g_id": L.unified_id.astype(str), "delegate_name": L.NAAM, "provincie": L.PROV,
                          "date": pd.to_datetime(L.date)})
        two = B.groupby("id").g_id.nunique()
        for k in two[two > 1].index:
            print(f"RAA id {k} carries several G ids: {sorted(B[B.id == k].g_id.unique())}")
        B["j"] = B.date.dt.year
        src = args.long_1610
    else:
        B = pd.read_parquet(args.bake, columns=["src_row", "j", "m", "d", "delegate_id", "delegate_name", "provincie"])
        B["id"] = B.delegate_id.astype(str)
        corr = json.loads((WS / "corrections.json").read_text())
        new = B.src_row.astype(int).astype(str).map(lambda k: corr.get(k, {}).get("to_id"))
        ch = new.notna() & (new.astype(str) != B.id)
        B.loc[ch, "id"] = new[ch].astype(str)
        print(f"corrections laid over the bake: {int(ch.sum())} rows")
        B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
        src = args.bake
    num = B.id.str.fullmatch(r"\d+")
    B["pid"] = None
    B.loc[num, "pid"] = B.loc[num, "id"].astype(int).map(lambda i: raa.canon.get(i, i))

    def terms_of(inst_ids, delegates_only=False):
        a = raa.a[raa.a.instelling_id.isin(inst_ids)].copy()
        if delegates_only:   # not the griffier, commies and other staff (in the SG by office, not in the lists)
            a = a[a.functie_id.map(raa.func).map(E.is_sg_delegate_function)]
        a["b"] = pd.to_numeric(a.beginjaar, errors="coerce")
        a["e"] = pd.to_numeric(a.eindjaar, errors="coerce").fillna(a.b)
        a = a.dropna(subset=["b"])
        t = defaultdict(list)
        for pid, b, e, pr in zip(a.pid, a.b, a.e, a.provincie_id):
            t[int(pid)].append((int(b), int(e), raa.prov.get(pr, "") if hasattr(raa, "prov") else ""))
        return t

    sg = terms_of(raa.sg_ids, delegates_only=True)
    gr = terms_of(set(raa.inst[raa.inst.astype(str).str.startswith("Gecommitteerde Raden van Holland")].index))

    def name(pid):
        r = raa.person(pid)
        if r is None:
            return ""
        return " ".join(str(x) for x in (r["voornaam"], r["tussenvoegsel"], r["geslachtsnaam"]) if pd.notna(x) and x)

    # --- our men ---------------------------------------------------------------------------------------------
    ours = []
    for key, g in B.groupby(B.pid.where(B.pid.notna(), B.id).astype(str)):
        y = g.j
        prov = g.provincie.astype(str).mode().iloc[0] if g.provincie.notna().any() else ""
        row = {"id": key, "rows": len(g), "days": g.date.nunique(), "first": g.date.min().date().isoformat(),
               "last": g.date.max().date().isoformat(), "province_in_data": prov}
        if not key.isdigit() or int(key) not in raa.p.index:
            row.update(cls="not in RAA", name=str(g.delegate_name.dropna().astype(str).mode().iloc[0])
                       if g.delegate_name.notna().any() else "", raa_terms="")
        else:
            pid = int(key)
            row["name"] = name(pid)
            r = raa.person(pid)
            row["born"], row["died"] = r["geboortejaar"], r["overlijdensjaar"]
            ts = sg.get(pid, [])
            if ts:
                inside = y.map(lambda v: any(b - args.gap <= v <= e + args.gap for b, e, _ in ts))
                share = inside.mean()
                row["cls"] = "RAA, SG term: " + ("all" if share == 1 else "most" if share >= 0.5 else "few")
                row["rows_outside_term"] = int((~inside).sum())
                row["raa_terms"] = "; ".join(f"SG {b}–{e} {p}" for b, e, p in sorted(ts))
            else:
                gts = gr.get(pid, [])
                cov = y.map(lambda v: any(b <= v <= e for b, e, _ in gts)).mean() if gts else 0
                row["cls"] = "RAA, GR Holland only" if cov > 0 else "RAA, no SG term"
                row["raa_terms"] = "; ".join(f"GR Holland {b}–{e}" for b, e, _ in sorted(gts))
                row["rows_outside_term"] = int(len(g) * (1 - cov))
        ours.append(row)
    O = pd.DataFrame(ours)
    cols = ["cls", "id", "name", "born", "died", "province_in_data", "first", "last", "rows", "days",
            "rows_outside_term", "raa_terms"]
    O = O.reindex(columns=cols).sort_values(["cls", "rows"], ascending=[True, False])

    # --- RAA SG men without rows -----------------------------------------------------------------------------
    have = set(O.id)
    adm = pd.read_parquet(FORM, columns=["date", "admitted_names"])
    adm["date"] = pd.to_datetime(adm.date, errors="coerce")
    adm = adm[adm.admitted_names.astype(str) != ""]
    surname_rows = B.groupby(["pid", "j"]).size() if B.pid.notna().any() else None
    sur_of = {}
    for pid in set(B.pid.dropna().astype(int)):
        r = raa.person(pid)
        sur_of[pid] = E._nl_low(r["geslachtsnaam"]).split()[-1] if r is not None and str(r["geslachtsnaam"]).strip() else ""
    rows_by_pid_year = B.dropna(subset=["pid"]).groupby([B.pid.dropna().astype(int), "j"]).size()
    def same_man(a_, b_) -> bool:
        """Same surname and first given name (rule likeness ≥ 0.9) and life years within 2 where both are known: one
        man under two RAA ids."""
        ra, rb = raa.person(a_), raa.person(b_)
        if ra is None or rb is None:
            return False
        ga, gb = E._nl_low(ra["voornaam"]).split()[:1], E._nl_low(rb["voornaam"]).split()[:1]
        sa, sb = E._nl_low(ra["geslachtsnaam"]), E._nl_low(rb["geslachtsnaam"])
        if not (bool(ga and gb) and likeness(ga[0], gb[0]) >= 0.9 and likeness(sa, sb) >= 0.9):
            return False
        # life years must agree where both ids have them (Fagel 1659–1746 is not Fagel 1674–1718)
        for col in ("geboortejaar", "overlijdensjaar"):
            x_, y_ = pd.to_numeric(ra[col], errors="coerce"), pd.to_numeric(rb[col], errors="coerce")
            if pd.notna(x_) and pd.notna(y_) and abs(x_ - y_) > 2:
                return False
        return True

    missing = []
    for pid, ts in sg.items():
        ts = [(b, e, p) for b, e, p in ts if b <= hi and e >= lo]
        if not ts or str(pid) in have:
            continue
        r = raa.person(pid)
        if r is None:
            continue
        sur = E._nl_low(r["geslachtsnaam"]).split()[-1] if str(r["geslachtsnaam"]).strip() else ""
        near, doubles = [], []
        if sur:
            for q, s in sur_of.items():
                if s and q != pid and likeness(sur, s) >= 0.85:
                    n = sum(int(rows_by_pid_year.get((q, yy), 0)) for b, e, _ in ts for yy in range(b, e + 1))
                    if n:
                        near.append(f"{q} {name(q)} ×{n}")
                        if same_man(pid, q):
                            doubles.append(f"{q} {name(q)}")
        a_hits = []
        if sur:
            for dt_, nm in zip(adm.date, adm.admitted_names.astype(str)):
                if pd.isna(dt_) or not any(b - 1 <= dt_.year <= e for b, e, _ in ts):
                    continue
                for one in nm.split(" | "):
                    w = E._nl_low(one).split()
                    if w and any(likeness(sur, x) >= 0.85 for x in w[1:] or w):
                        a_hits.append(f"{dt_.date()} {one}")
        missing.append({"id": pid, "name": name(pid), "born": r["geboortejaar"], "died": r["overlijdensjaar"],
                        "raa_sg_terms": "; ".join(f"{b}–{e} {p}" for b, e, p in sorted(ts)),
                        "first_term": min(b for b, _, _ in ts),
                        "raa_double_of": "; ".join(doubles),
                        "same_surname_with_rows_in_term": "; ".join(near[:4]),
                        "admission_in_resolutions": "; ".join(a_hits[:3])})
    M = pd.DataFrame(missing).sort_values("first_term")
    M["hint"] = ["RAA double (same name)" if dbl else "possible wrong link" if s else "admitted, no rows" if a else ""
                 for dbl, s, a in zip(M.raa_double_of, M.same_surname_with_rows_in_term, M.admission_in_resolutions)]

    S1 = O.groupby("cls").agg(men=("id", "size"), rows=("rows", "sum")).reset_index()
    S2 = M.hint.replace("", "no hint").value_counts().rename_axis("RAA SG men without rows").reset_index(name="men")
    O["decade"] = O["first"].str[:3] + "0s"
    S3 = O.pivot_table(index="decade", columns="cls", values="id", aggfunc="count", fill_value=0)
    print(S1.to_string(index=False)); print(S2.to_string(index=False))
    print(f"RAA men with an SG term in {lo}–{hi}: {sum(1 for ts in sg.values() if any(b <= hi and e >= lo for b, e, _ in ts))}; "
          f"without rows: {len(M)}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(args.out) as xw:
        pd.DataFrame({"readme": __doc__.strip().splitlines() + ["", f"Period {lo}–{hi}; attendance: {src}"]}).to_excel(
            xw, sheet_name="readme", index=False)
        S1.to_excel(xw, sheet_name="summary", index=False)
        S2.to_excel(xw, sheet_name="summary", index=False, startrow=len(S1) + 3)
        S3.to_excel(xw, sheet_name="by_decade")
        O.drop(columns="decade").to_excel(xw, sheet_name="in_attendance", index=False)
        M.to_excel(xw, sheet_name="raa_sg_without_rows", index=False)
    print(f"written {args.out}")


if __name__ == "__main__":
    main()
