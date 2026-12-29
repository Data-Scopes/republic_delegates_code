#!/usr/bin/env python3
"""Build and apply 18c president realignment patches for final_release.

Workflow (patchfile, not in-place mutation):

1. **write-patch** — compute president track, emit reviewable patch under
   ``release/patches/president_18c_<target>.json`` (+ ``.ops.parquet``).
2. **apply** — copy ``final_release_<base>`` → ``final_release_<target>`` and apply patch.

Sources merged into the president track:
  - rc6 ``attendance_long`` ``class=president``
  - old18 inline offset recovery
  - old18 identification recovery (legacy delegate_id → g_id)
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
from local_paths import local_path  # noqa: E402

PREV_RELEASE = "20260630"
NEW_RELEASE = "20260701"
REPO_ROOT = Path(__file__).resolve().parent
PREV_DIR = REPO_ROOT / "release" / f"final_release_{PREV_RELEASE}"
NEW_DIR = REPO_ROOT / "release" / f"final_release_{NEW_RELEASE}"
PATCH_DIR = REPO_ROOT / "release" / "patches"
PATCH_STEM = f"president_18c_{NEW_RELEASE}"
ATTENDANCE_LONG = REPO_ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
OLD18_DELEGATES = local_path("old_delegates") / "18thc_delegates.json"
UNIQUE_DELEGATES = local_path("old_delegates") / "delegates_1700_1795_unique_20241108.json"
FRIEZEN_PRES = local_path("old_delegates") / "controle_202409/friezen_pres_20241016.xlsx"
G_NUMBERS = REPO_ROOT / "release/1705_1795/release_20260701/g_number_assignment.json"
PATCH_SCHEMA_VERSION = 1


def _norm_id(series: pd.Series) -> pd.Series:
    return series.astype(str).str.replace(r"\.0$", "", regex=True)


def _period_to_epoch_ms(period: pd.Period) -> int:
    ts = period.to_timestamp()
    return int(ts.tz_localize("UTC").value // 10**6)


def _epoch_ms_to_period(series: pd.Series) -> pd.PeriodIndex:
    ts = pd.to_datetime(series, unit="ms", utc=True).dt.tz_convert(None)
    return ts.dt.to_period("D")


def _add_period(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["_period"] = pd.PeriodIndex(
        pd.to_datetime(
            dict(year=out["j"].astype(int), month=out["m"].astype(int), day=out["d"].astype(int))
        ),
        freq="D",
    )
    return out


def _build_id_maps(persons: pd.DataFrame, extended: pd.DataFrame, g: pd.DataFrame) -> dict[str, str]:
    """Map legacy delegate ids / names → final_release ``g_id``."""
    maps: dict[str, str] = {}

    persons = persons.copy()
    persons["RAA_str"] = _norm_id(persons["RAA_nr"])
    raa_to_gid = persons.set_index("RAA_str")["id"].astype(str).to_dict()
    maps.update(raa_to_gid)

    for _, row in g.iterrows():
        cid = str(row["cons_id"])
        gid = str(row["g_id"])
        if cid and cid != "nan" and gid and gid != "nan":
            maps[cid] = gid

    ext = extended.dropna(subset=["g_id"]).drop_duplicates("cons_id_str", keep="first")
    for _, row in ext.iterrows():
        cid = str(row["cons_id_str"])
        gid = str(row["g_id"])
        if cid and cid != "nan" and gid and gid != "nan":
            maps[cid] = gid
        raa = _norm_id(pd.Series([row.get("RAA_nr")])).iloc[0]
        if raa and raa != "nan" and raa in raa_to_gid:
            maps[cid] = raa_to_gid[raa]

    if UNIQUE_DELEGATES.is_file():
        uq = pd.DataFrame(json.loads(UNIQUE_DELEGATES.read_text()))
        uq["RAA_str"] = _norm_id(uq["RAA_nr"])
        for _, row in uq.iterrows():
            raa = str(row["RAA_str"])
            if raa in raa_to_gid:
                maps[raa] = raa_to_gid[raa]
                continue
            uq_name = str(row.get("name", "")).strip()
            if not uq_name:
                continue
            hits = persons[persons["delegate_name"].str.contains(uq_name.split(",")[0], na=False, regex=False)]
            if len(hits) == 1:
                maps[raa] = str(hits.iloc[0]["id"])

    if FRIEZEN_PRES.is_file():
        fz = pd.read_excel(FRIEZEN_PRES)
        for _, row in fz.iterrows():
            for col in ("delegate_id", "persoon_id", "id_regent_orig"):
                if col not in fz.columns:
                    continue
                key = str(row[col]).strip()
                if not key or key == "nan":
                    continue
                pid = _norm_id(pd.Series([row.get("persoon_id")])).iloc[0]
                if pid in raa_to_gid:
                    maps[key] = raa_to_gid[pid]
                if key in raa_to_gid:
                    maps[key] = raa_to_gid[key]

    for _, row in persons.iterrows():
        name = str(row.get("delegate_name", "")).strip()
        if name:
            maps[f"name:{name}"] = str(row["id"])

    try:
        import sys

        gnb_root = local_path("gnb_analysis")
        if gnb_root.is_dir() and str(gnb_root) not in sys.path:
            sys.path.insert(0, str(gnb_root))
        from gnb_analysis.identity.abbrd_maps import extend_id_maps_with_abbrd

        maps = extend_id_maps_with_abbrd(maps)
    except Exception:
        pass

    return maps


def _resolve_g_id(row: pd.Series, id_maps: dict[str, str]) -> str | None:
    did = row.get("delegate_id")
    if pd.notna(did):
        key = str(did).strip()
        if key in id_maps:
            return id_maps[key]
        key_num = key.replace(".0", "")
        if key_num in id_maps:
            return id_maps[key_num]

    fullname = str(row.get("fullname", "")).strip()
    if fullname:
        hit = id_maps.get(f"name:{fullname}")
        if hit:
            return hit

    return None


def load_president_track_rc6(persons: pd.DataFrame, g: pd.DataFrame) -> pd.DataFrame:
    long = pd.read_parquet(ATTENDANCE_LONG)
    pres = long[long["class"].astype(str).str.lower() == "president"].copy()
    pres = _add_period(pres)
    pres["cons_id"] = _norm_id(pres["cons_id_str"])
    pres = pres.merge(g[["cons_id", "g_id"]], on="cons_id", how="left")

    persons_idx = persons.set_index(_norm_id(persons["RAA_nr"]))
    missing = pres["g_id"].isna()
    if missing.any():
        pres.loc[missing, "g_id"] = pres.loc[missing, "cons_id"].map(persons_idx["id"])

    pres["g_id"] = pres["g_id"].astype(str)
    pres = pres[pres["g_id"].notna() & (pres["g_id"] != "nan")].copy()
    pres["source"] = "attendance_long_rc6"
    return pres.drop_duplicates(subset=["_period", "g_id"], keep="first")


def load_recovery_track(
    pres_rc6_days: set[str],
    persons: pd.DataFrame,
    extended: pd.DataFrame,
    g: pd.DataFrame,
) -> tuple[pd.DataFrame, int]:
    """Recover presidents demoted to delegate in rc6 (inline span still in old18)."""
    if not OLD18_DELEGATES.is_file():
        return pd.DataFrame(), 0

    old18 = pd.DataFrame(json.loads(OLD18_DELEGATES.read_text()))
    old18 = _add_period(old18)
    pres18 = old18[old18["class"].astype(str).str.lower() == "president"].copy()
    pres18["date"] = pres18["_period"].astype(str)

    long = _add_period(pd.read_parquet(ATTENDANCE_LONG))
    deleg = long[long["class"].astype(str).str.lower() == "delegate"]
    first_del = (
        deleg[deleg["offset"] >= 0]
        .sort_values(["_period", "offset"])
        .drop_duplicates("_period", keep="first")
        .assign(date=lambda d: d["_period"].astype(str))
    )

    id_maps = _build_id_maps(persons, extended, g)
    rows: list[dict] = []
    unresolved = 0
    merged = pres18.merge(
        first_del[["date", "offset"]],
        on="date",
        suffixes=("_pres", "_del"),
    )
    merged = merged[merged["offset_pres"] == merged["offset_del"]]
    merged = merged[~merged["date"].isin(pres_rc6_days)]

    for _, row in merged.iterrows():
        g_id = _resolve_g_id(row, id_maps)
        if not g_id:
            unresolved += 1
            continue
        period = pd.Period(row["date"], freq="D")
        rows.append(
            {
                "_period": period,
                "g_id": g_id,
                "fullname": row.get("fullname"),
                "provincie": row.get("provincie"),
                "cons_id": _norm_id(pd.Series([row.get("delegate_id")])).iloc[0],
                "source": "old18_inline_recovery",
            }
        )

    if not rows:
        return pd.DataFrame(), unresolved
    out = pd.DataFrame(rows)
    return out.drop_duplicates(subset=["_period", "g_id"], keep="first"), unresolved


def load_identification_recovery(
    covered_days: set[str],
    persons: pd.DataFrame,
    extended: pd.DataFrame,
    g: pd.DataFrame,
) -> tuple[pd.DataFrame, int]:
    """Recover old18 presidents on still-gap days via expanded id concordance."""
    if not OLD18_DELEGATES.is_file():
        return pd.DataFrame(), 0

    old18 = pd.DataFrame(json.loads(OLD18_DELEGATES.read_text()))
    old18 = _add_period(old18)
    pres18 = old18[old18["class"].astype(str).str.lower() == "president"].copy()
    pres18["date"] = pres18["_period"].astype(str)
    pres18 = pres18[~pres18["date"].isin(covered_days)]
    pres18 = pres18.drop_duplicates(subset=["date"], keep="first")

    id_maps = _build_id_maps(persons, extended, g)
    rows: list[dict] = []
    unresolved = 0
    for _, row in pres18.iterrows():
        g_id = _resolve_g_id(row, id_maps)
        if not g_id:
            unresolved += 1
            continue
        rows.append(
            {
                "_period": row["_period"],
                "g_id": g_id,
                "fullname": row.get("fullname"),
                "provincie": row.get("provincie"),
                "cons_id": _norm_id(pd.Series([row.get("delegate_id")])).iloc[0],
                "source": "old18_identification_recovery",
            }
        )

    if not rows:
        return pd.DataFrame(), unresolved
    return pd.DataFrame(rows).drop_duplicates(subset=["_period", "g_id"], keep="first"), unresolved


def load_combined_president_track(persons: pd.DataFrame, extended: pd.DataFrame, g: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    rc6 = load_president_track_rc6(persons, g)
    pres_days = set(rc6["_period"].astype(str))
    recovery, recovery_unresolved = load_recovery_track(pres_days, persons, extended, g)

    combined = pd.concat([rc6, recovery], ignore_index=True)
    combined = combined.drop_duplicates(subset=["_period", "g_id"], keep="first")
    covered = set(combined["_period"].astype(str))

    id_recovery, id_unresolved = load_identification_recovery(covered, persons, extended, g)
    combined = pd.concat([combined, id_recovery], ignore_index=True)
    combined = combined.drop_duplicates(subset=["_period", "g_id"], keep="first")

    meta = {
        "rc6_rows": len(rc6),
        "recovery_rows": len(recovery),
        "recovery_unresolved": recovery_unresolved,
        "identification_recovery_rows": len(id_recovery),
        "identification_unresolved": id_unresolved,
        "combined_rows": len(combined),
    }
    return combined, meta


def compute_president_operations(
    pres: pd.DataFrame, persons: pd.DataFrame, *, prev_att_path: Path
) -> tuple[list[dict], dict]:
    """Return patch operations (assign existing row or insert) plus stats."""
    att = pd.read_json(prev_att_path)
    att["_period"] = _epoch_ms_to_period(att["date"])
    att["id_str"] = att["id"].astype(str)

    persons_by_id = persons.set_index("id")
    stats: dict = {
        "prev_president_rows": int((att["president"] == 1).sum()),
        "president_track_rows": int((pres["source"] == "attendance_long_rc6").sum()) if "source" in pres.columns else len(pres),
        "recovery_rows": int((pres["source"] == "old18_inline_recovery").sum()) if "source" in pres.columns else 0,
        "identification_recovery_rows": int((pres["source"] == "old18_identification_recovery").sum()) if "source" in pres.columns else 0,
        "matched_existing": 0,
        "inserted_rows": 0,
        "recovery_matched": 0,
        "recovery_inserted": 0,
        "identification_matched": 0,
        "identification_inserted": 0,
        "provincie_updated": 0,
        "unresolved": [],
    }

    operations: list[dict] = [{"op": "clear_president_flags"}]

    for _, row in pres.iterrows():
        g_id = row["g_id"]
        period = row["_period"]
        source = row.get("source", "attendance_long_rc6")
        date_iso = str(period)
        date_ms = _period_to_epoch_ms(period)
        mask = (att["_period"] == period) & (att["id_str"] == g_id)
        long_prov = row.get("provincie")
        prov = None if pd.isna(long_prov) or not str(long_prov).strip() else str(long_prov).strip()

        if mask.any():
            stats["matched_existing"] += 1
            if source == "old18_inline_recovery":
                stats["recovery_matched"] += 1
            if source == "old18_identification_recovery":
                stats["identification_matched"] += 1
            if prov and att.loc[mask, "provincie"].iloc[0] != prov:
                stats["provincie_updated"] += 1
            operations.append(
                {
                    "op": "assign",
                    "date": date_iso,
                    "date_ms": date_ms,
                    "g_id": g_id,
                    "source": source,
                    "provincie": prov,
                }
            )
            continue

        pinfo = persons_by_id.loc[g_id] if g_id in persons_by_id.index else None
        birth = row.get("geboortejaar")
        death = row.get("overlijdensjaar")
        name = row.get("fullname") or row.get("delegate_name")
        provincie = prov
        raa = row.get("cons_id")
        if pinfo is not None:
            birth = pinfo.get("birth_year", birth)
            death = pinfo.get("death_year", death)
            name = pinfo.get("delegate_name", name)
            if not provincie:
                provincie = pinfo.get("provincie", provincie)
            raa = pinfo.get("RAA_nr", raa)

        try:
            raa_int = int(float(raa))
        except (TypeError, ValueError):
            pinfo_raa = persons_by_id.loc[g_id]["RAA_nr"] if g_id in persons_by_id.index else None
            try:
                raa_int = int(float(pinfo_raa))
            except (TypeError, ValueError):
                stats["unresolved"].append(
                    {"period": date_iso, "g_id": g_id, "source": source, "reason": "invalid RAA_nr"}
                )
                continue

        insert_row = {
            "id": g_id,
            "delegate_name": name,
            "birth_year": birth,
            "death_year": death,
            "provincie": provincie,
            "date": date_ms,
            "delegate": 1,
            "president": 1,
            "RAA_nr": raa_int,
        }
        stats["inserted_rows"] += 1
        if source == "old18_inline_recovery":
            stats["recovery_inserted"] += 1
        if source == "old18_identification_recovery":
            stats["identification_inserted"] += 1
        operations.append(
            {
                "op": "insert",
                "date": date_iso,
                "date_ms": date_ms,
                "g_id": g_id,
                "source": source,
                "row": insert_row,
            }
        )

    stats["new_president_rows"] = stats["prev_president_rows"] - stats["prev_president_rows"] + stats["matched_existing"] + stats["inserted_rows"]
    stats["assign_rows"] = stats["matched_existing"]
    stats["president_dates"] = len({op["date"] for op in operations if op["op"] in ("assign", "insert")})
    stats["new_total_rows"] = len(att) + stats["inserted_rows"]
    return operations, stats


def apply_operations(att: pd.DataFrame, operations: list[dict]) -> pd.DataFrame:
    """Apply patch operations to an attendance dataframe."""
    out = att.copy()
    out["_period"] = _epoch_ms_to_period(out["date"])
    out["id_str"] = out["id"].astype(str)
    out["date_key"] = out["_period"].astype(str)

    assigns: list[dict] = []
    inserts: list[dict] = []
    for op in operations:
        if op["op"] == "clear_president_flags":
            out["president"] = 0
        elif op["op"] == "assign":
            assigns.append(op)
        elif op["op"] == "insert":
            inserts.append(op["row"])
        else:
            raise ValueError(f"unknown op: {op['op']}")

    if assigns:
        assign_df = pd.DataFrame(assigns)
        assign_df["key"] = assign_df["date"] + "|" + assign_df["g_id"].astype(str)
        out["key"] = out["date_key"] + "|" + out["id_str"]
        assign_keys = set(assign_df["key"])
        out_keys = set(out.loc[out["key"].isin(assign_keys), "key"])
        missing_keys = assign_keys - out_keys
        if missing_keys:
            raise ValueError(f"assign: {len(missing_keys)} keys not found; sample: {list(missing_keys)[:5]}")
        # One president flag per (date, g_id) — first matching attendance row only.
        hit_idx = out[out["key"].isin(assign_keys)].drop_duplicates("key", keep="first").index
        out.loc[hit_idx, "president"] = 1
        prov_map = assign_df.dropna(subset=["provincie"]).drop_duplicates("key").set_index("key")["provincie"]
        if not prov_map.empty:
            hit_keys = out.loc[hit_idx, "key"]
            out.loc[hit_idx, "provincie"] = hit_keys.map(prov_map).where(hit_keys.map(prov_map).notna(), out.loc[hit_idx, "provincie"])
        out = out.drop(columns=["key"])

    if inserts:
        out = pd.concat([out, pd.DataFrame(inserts)], ignore_index=True)

    return out.drop(columns=["_period", "id_str", "date_key"])


def write_patch_file(
    operations: list[dict],
    stats: dict,
    *,
    base_release: str,
    target_release: str,
    patch_dir: Path,
    stem: str,
) -> tuple[Path, Path]:
    patch_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = patch_dir / f"{stem}.json"
    ops_path = patch_dir / f"{stem}.ops.parquet"

    ops_df = pd.DataFrame([op for op in operations if op["op"] != "clear_president_flags"])
    if not ops_df.empty and "row" in ops_df.columns:
        ops_df["row_json"] = ops_df["row"].apply(lambda r: json.dumps(r) if isinstance(r, dict) else None)
        ops_df = ops_df.drop(columns=["row"])
    ops_df.to_parquet(ops_path, index=False)

    manifest = {
        "schema_version": PATCH_SCHEMA_VERSION,
        "patch_id": stem,
        "base_release": base_release,
        "target_release": target_release,
        "target_file": "attendance_1705_1795.json",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "operations_file": ops_path.name,
        "step_count": len(operations),
        "step_summary": {
            "clear_president_flags": 1,
            "assign": int((ops_df["op"] == "assign").sum()) if not ops_df.empty else 0,
            "insert": int((ops_df["op"] == "insert").sum()) if not ops_df.empty else 0,
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path, ops_path


def load_patch_file(manifest_path: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ops_path = manifest_path.parent / manifest["operations_file"]
    ops_df = pd.read_parquet(ops_path)
    operations: list[dict] = [{"op": "clear_president_flags"}]
    for _, row in ops_df.iterrows():
        op = row.to_dict()
        if pd.notna(op.get("row_json")):
            op["row"] = json.loads(op["row_json"])
            del op["row_json"]
        for key in list(op.keys()):
            if pd.isna(op[key]):
                del op[key]
        operations.append(op)
    return manifest, operations


def write_release_notes(stats: dict, *, target_release: str, base_release: str, out_dir: Path) -> None:
    notes = f"""# final_release_{target_release}

## Change from {base_release}

**18th-c. president identification recovery** — `attendance_1705_1795.json` only.
Applied from patch `release/patches/president_18c_{target_release}.json`.

1. **rc6 track** — `class=president` from `attendance_long` (unchanged)
2. **old18 offset recovery** — inline presidents where president offset = first delegate offset
3. **old18 identification recovery** — remaining gap days from `18thc_delegates.json` with legacy
   `delegate_id` resolved via `delegates_1700_1795_unique`, `friezen_pres`, extended `cons_id_str`, and persons `RAA_nr`

| Metric | {base_release} | {target_release} |
|--------|----------------|------------------|
| `president=1` rows | {stats['prev_president_rows']:,} | {stats.get('new_president_rows', stats['assign_rows'] + stats['inserted_rows']):,} |
| rc6 president track | {stats['president_track_rows']:,} | (same) |
| offset recovery rows | — | {stats['recovery_rows']:,} |
| identification recovery rows | — | {stats.get('identification_recovery_rows', 0):,} |
| identification matched / inserted | — | {stats.get('identification_matched', 0):,} / {stats.get('identification_inserted', 0):,} |

Persons files and other period attendance JSON are unchanged (copied from {base_release}).

Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}
"""
    (out_dir / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")


def build_patch(*, base_dir: Path, patch_dir: Path, stem: str, base_release: str, target_release: str) -> tuple[dict, list[dict]]:
    persons = pd.read_json(base_dir / "delegates_1705_1795.json")
    extended = pd.read_json(base_dir / "delegates_1705_1795_extended.json")
    g = pd.read_json(G_NUMBERS)
    g["cons_id"] = _norm_id(g["cons_id_str"])

    pres, track_meta = load_combined_president_track(persons, extended, g)
    operations, stats = compute_president_operations(
        pres, persons, prev_att_path=base_dir / "attendance_1705_1795.json"
    )
    stats.update(track_meta)
    stats["new_president_rows"] = stats["assign_rows"] + stats["inserted_rows"]
    return {"operations": operations, "stats": stats, "base_release": base_release, "target_release": target_release}


def cmd_write_patch(args: argparse.Namespace) -> None:
    base_dir = REPO_ROOT / "release" / f"final_release_{args.base_release}"
    if not base_dir.is_dir():
        raise SystemExit(f"Missing base release: {base_dir}")

    result = build_patch(
        base_dir=base_dir,
        patch_dir=PATCH_DIR,
        stem=args.stem or f"president_18c_{args.target_release}",
        base_release=args.base_release,
        target_release=args.target_release,
    )
    stats = result["stats"]
    print(json.dumps(stats, indent=2))
    if stats["unresolved"]:
        print(f"WARNING: {len(stats['unresolved'])} unresolved president rows")

    if args.dry_run:
        print("Dry run — no patch file written.")
        return

    manifest_path, ops_path = write_patch_file(
        result["operations"],
        stats,
        base_release=args.base_release,
        target_release=args.target_release,
        patch_dir=PATCH_DIR,
        stem=args.stem or f"president_18c_{args.target_release}",
    )
    print(f"Wrote patch manifest: {manifest_path}")
    print(f"Wrote patch ops:      {ops_path}")


def cmd_apply(args: argparse.Namespace) -> None:
    manifest_path = Path(args.patch)
    if not manifest_path.is_file():
        manifest_path = PATCH_DIR / args.patch
    if not manifest_path.is_file():
        raise SystemExit(f"Patch not found: {args.patch}")

    manifest, operations = load_patch_file(manifest_path)
    base_release = manifest["base_release"]
    target_release = manifest["target_release"]
    stats = manifest["stats"]

    base_dir = REPO_ROOT / "release" / f"final_release_{base_release}"
    out_dir = REPO_ROOT / "release" / f"final_release_{target_release}"
    if not base_dir.is_dir():
        raise SystemExit(f"Missing base release: {base_dir}")
    if out_dir.exists() and not args.force:
        raise SystemExit(f"Refusing to overwrite existing release: {out_dir} (use --force)")

    att = pd.read_json(base_dir / "attendance_1705_1795.json")
    patched = apply_operations(att, operations)

    if args.dry_run:
        print(json.dumps({"would_write": str(out_dir), "new_president_rows": int((patched["president"] == 1).sum())}, indent=2))
        print("Dry run — no release written.")
        return

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for path in base_dir.iterdir():
        if path.name == "attendance_1705_1795.json":
            continue
        shutil.copy2(path, out_dir / path.name)

    patched.to_json(out_dir / "attendance_1705_1795.json", orient="records", indent=2)
    stats = dict(stats)
    stats["new_president_rows"] = int((patched["president"] == 1).sum())
    stats["new_total_rows"] = len(patched)
    (out_dir / "president_patch_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    shutil.copy2(manifest_path, out_dir / manifest_path.name)
    shutil.copy2(manifest_path.parent / manifest["operations_file"], out_dir / manifest["operations_file"])
    write_release_notes(stats, target_release=target_release, base_release=base_release, out_dir=out_dir)
    print(f"Wrote {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    write_p = sub.add_parser("write-patch", help="Build reviewable patch file (default workflow)")
    write_p.add_argument("--base-release", default=PREV_RELEASE)
    write_p.add_argument("--target-release", default=NEW_RELEASE)
    write_p.add_argument("--stem", default=None, help="Patch filename stem (default president_18c_<target>)")
    write_p.add_argument("--dry-run", action="store_true")
    write_p.set_defaults(func=cmd_write_patch)

    apply_p = sub.add_parser("apply", help="Apply patch file → new final_release directory")
    apply_p.add_argument("patch", help="Path to patch manifest .json")
    apply_p.add_argument("--dry-run", action="store_true")
    apply_p.add_argument("--force", action="store_true", help="Overwrite existing target release")
    apply_p.set_defaults(func=cmd_apply)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
