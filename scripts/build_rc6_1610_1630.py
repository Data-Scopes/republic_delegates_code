#!/usr/bin/env python3
"""1610–1630 v1.0-rc6: rc5 with the Schagen delegates reconciled (user 2026-12-29: "reconcile schagen").

G02019 ("C.M. Schagen", RAA 14966, 147 rows 1610–1625) held three men, by the RGP index (vol. 1, 2, 6, 7) and the
RAA terms (``docs/INDEX_1610_1630.md``):
- 1610-03-17 .. 1614-02-01 (8 rows, once president): Johan van Beyeren, heer van Schagen, "gedeputeerde voor Holland"
  (index vol. 1 and 2) = RAA 20892 Johan van Beyeren van Schagen (1544–1618) → new G02393;
- 1624-03-19 (1 row): Cornelis Matthijsz. Schagen, "burgemeester van Alkmaar, gedeputeerde ter S.G. maart 1624"
  (index vol. 6) = RAA 14580 (vroedschap Alkmaar) → new G02394;
- 1625-05 .. 1625-12 (138 rows): Pieter Jansz. van Schagen, RAA 14966 (SG 1625-05-01 .. 1628-04-30; index vol. 7),
  the same man as G02355 (1626-01-01 .. 1628-03-24, 427 rows): split at the edition seam like the 17 pairs merged in
  rc4, left out there because G02019 held more than one man. G02355 merges into G02019 (the lower G is kept, as in
  rc4); G02019 keeps RAA 14966, as in release 1.0.

Left as it is: G02354 "Schagen, Cornelis Matthijsz." (1 row 1627-05-12, RAA 14518 of Medemblik); whether he is the
Alkmaar burgemeester of 1624 (14580) is not settled.

Delegates: G02019 renamed to Pieter Jansz., dates span both; G02355 goes; two new rows. Long: rows re-keyed by
date. Wide: G02019's row split by date over the three ids, G02355's values added to G02019. Lookups follow. Writes
rc6 files beside rc5 and ``g_changes_1610_1630_v1.0-rc6.csv``. Refuses to overwrite.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_rc2_1610_1630 import CONS  # noqa: E402

OLD, NEW = "v1.0-rc5", "v1.0-rc6"
SRC, MERGED = "G02019", "G02355"
NEWMEN = {  # G: (RAA, NAAM, first date, last date, note)
    "G02393": ("20892", "Beyeren van Schagen, Johan van", "1610-01-01", "1616-12-31",
               "index vol. 1–2: Johan van Beyeren, heer van Schagen, gedeputeerde voor Holland"),
    "G02394": ("14580", "Schagen, Cornelis Matthijsz.", "1624-01-01", "1624-12-31",
               "index vol. 6: Cornelis Matthijsz. Schagen, burgemeester van Alkmaar, gedeputeerde maart 1624"),
}
PIETER = ("14966", "Schagen, Pieter Jansz.", "1625-05-01", "1628-04-30",
          "RAA SG term 1625-05-01..1628-04-30; index vol. 7; merged with G02355 (split at the edition seam)")


def target(date: str) -> str:
    for g, (_, _, d0, d1, _) in NEWMEN.items():
        if d0 <= date <= d1:
            return g
    if PIETER[2] <= date <= PIETER[3]:
        return SRC
    raise SystemExit(f"{SRC} row on {date} fits no man")


def main() -> None:
    for f in ("delegates", "attendance_long", "attendance_wide"):
        if (CONS / f"{f}_1610_1630_{NEW}.parquet").exists():
            raise SystemExit(f"{f} {NEW} exists: not overwritten")
    d = pd.read_parquet(CONS / f"delegates_1610_1630_{OLD}.parquet")
    a = pd.read_parquet(CONS / f"attendance_long_1610_1630_{OLD}.parquet")
    w = pd.read_parquet(CONS / f"attendance_wide_1610_1630_{OLD}.parquet")
    lk = json.loads((CONS / f"delegate_id_lookups_1610_1630_{OLD}.json").read_text())
    assert not set(NEWMEN) & set(d.unified_id), "new G numbers in use"
    used = set(d.matched_id.dropna().astype(str))
    assert not {v[0] for v in NEWMEN.values()} & used, "new RAA ids already on a delegate"

    # long
    src = a.unified_id == SRC
    a.loc[src, "unified_id"] = [target(x) for x in a.loc[src, "date"]]
    a.loc[a.unified_id == MERGED, "unified_id"] = SRC
    log = []
    for g in [SRC, *NEWMEN]:
        raa, naam, *_ , note = (PIETER if g == SRC else NEWMEN[g])
        m = a.unified_id == g
        a.loc[m, ["NAAM", "matched_id"]] = [naam, raa]
        if g != SRC:
            a.loc[m, "Id_persoon"] = float("nan")
        x = a[m]
        log.append({"G": g, "RAA": raa, "name": naam, "rows": int(m.sum()), "first": x.date.min(),
                    "last": x.date.max(), "from": f"{SRC}" + (f" + {MERGED}" if g == SRC else ""), "evidence": note})
    assert not a.duplicated(["unified_id", "date"]).any()

    # delegates
    base = d[d.unified_id == SRC].iloc[0]
    pid = d.loc[d.unified_id == MERGED, "Id_persoon"].iloc[0]
    i = d.index[d.unified_id == SRC][0]
    span = a[a.unified_id == SRC].date
    d.loc[i, ["NAAM", "min_date", "max_date", "Id_persoon"]] = [PIETER[1], span.min(), span.max(), pid]
    d = d[d.unified_id != MERGED]
    rows = []
    for g, (raa, naam, *_rest) in NEWMEN.items():
        s = a[a.unified_id == g].date
        r = base.copy()
        r[["unified_id", "matched_id", "NAAM", "Id_persoon", "min_date", "max_date"]] = \
            [g, raa, naam, float("nan"), s.min(), s.max()]
        rows.append(r)
    d = pd.concat([d, pd.DataFrame(rows)], ignore_index=True)

    # wide
    dates = [c for c in w.columns if c[:2] == "16"]
    ws = w[w.unified_id == SRC].iloc[0]
    wm = w[w.unified_id == MERGED].iloc[0]
    new_w = []
    for g, (raa, naam, *_rest) in NEWMEN.items():
        r = ws.copy()
        r[["unified_id", "NAAM", "matched_id", "Id_persoon"]] = [g, naam, raa, float("nan")]
        r[dates] = [ws[c] if (ws[c] > 0 and target(c) == g) else 0.0 for c in dates]
        r["is_president"] = bool((a[(a.unified_id == g)].is_president > 0).any())
        new_w.append(r)
    j = w.index[w.unified_id == SRC][0]
    w.loc[j, dates] = [ws[c] if (ws[c] > 0 and target(c) == SRC) else wm[c] for c in dates]
    w.loc[j, ["NAAM", "matched_id", "Id_persoon"]] = [PIETER[1], PIETER[0], pid]
    w.loc[j, "is_president"] = bool((a[a.unified_id == SRC].is_president > 0).any())
    w = pd.concat([w[w.unified_id != MERGED], pd.DataFrame(new_w)], ignore_index=True)

    # checks: wide agrees with long for the touched ids
    for g in [SRC, *NEWMEN]:
        lw = w[w.unified_id == g].iloc[0][dates]
        assert int((lw > 0).sum()) == int((a.unified_id == g).sum()), g
    assert set(a.unified_id) <= set(d.unified_id) and len(a) == len(pd.read_parquet(
        CONS / f"attendance_long_1610_1630_{OLD}.parquet"))

    lk = {"matched_id_to_unified": {m: g for m, g in zip(d.matched_id, d.unified_id) if isinstance(m, str) and m},
          "id_persoon_to_unified": {p: (SRC if g == MERGED else g) for p, g in lk["id_persoon_to_unified"].items()}}
    d.to_parquet(CONS / f"delegates_1610_1630_{NEW}.parquet", index=False)
    a.to_parquet(CONS / f"attendance_long_1610_1630_{NEW}.parquet", index=False)
    w.to_parquet(CONS / f"attendance_wide_1610_1630_{NEW}.parquet", index=False)
    (CONS / f"delegate_id_lookups_1610_1630_{NEW}.json").write_text(
        json.dumps(lk, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lg = pd.DataFrame(log)
    lg.to_csv(CONS / f"g_changes_1610_1630_{NEW}.csv", index=False)
    print(lg.drop(columns="evidence").to_string(index=False))
    print(f"delegates {len(d)}; attendance rows {len(a)}; wide {w.shape}")


if __name__ == "__main__":
    main()
