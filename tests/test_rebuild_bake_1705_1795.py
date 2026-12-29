"""Unit tests for scripts/rebuild_bake_1705_1795.py on small fixtures (no real data).

uv run --with pytest --with pandas --with pyarrow --with tabulate pytest tests/test_rebuild_bake_1705_1795.py
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

_p = Path(__file__).resolve().parents[1] / "scripts" / "rebuild_bake_1705_1795.py"
_spec = importlib.util.spec_from_file_location("rebuild_bake", _p)
rb = importlib.util.module_from_spec(_spec)
sys.modules["rebuild_bake"] = rb
_spec.loader.exec_module(rb)


def src(ids):
    """Source rows with distinct KEYs; row i has offset i."""
    return pd.DataFrame({"j": 1750, "m": 1, "d": 1, "offset": range(len(ids)), "end": range(1, len(ids) + 1),
                         "lowerpattern": [f"form{i}" for i in range(len(ids))], "delegate_id": ids})


def L(col):
    """Column as a list with every missing value as None."""
    return [None if pd.isna(v) else v for v in col]


def layers(**files):
    return {n: rb.entries_from_json(files.get(n, {})) for n in rb.APP_ORDER}


def run(ids, opt=rb.Options(), remap=None, splits=None, **files):
    t, e = rb.rebuild(src(ids), layers(**files), remap or {}, splits or {}, opt)
    return t, e


LEGACY = rb.Options(legacy_loader=True)


# ------------------------------------------------------------ ids
@pytest.mark.parametrize("v,want", [
    ("123", "123"), ("123.0", "123"), (123, "123"), (123.0, "123"), (None, ""), (float("nan"), ""),
    ({"to_id": "77"}, "77"), ("{'to_id': '88', 'source': 'x'}", "88"),
    ("{'to_id': \"{'to_id': '99'}\"}", "99"), ("republic_add_155", "republic_add_155"),
])
def test_resolve_id(v, want):
    assert rb.resolve_id(v) == want


@pytest.mark.parametrize("v,want", [("123", "123"), ("123.0", "123"), ("republic_add_155", rb.NA),
                                    ("", rb.NA), (None, rb.NA), ("-20", "-20")])
def test_legacy_loader_coerces_non_numeric(v, want):
    assert rb.legacy_load_id(v) == want


# ------------------------------------------------------------ loader
def test_legacy_loader_drops_republic_add_rows():
    t, _ = run(["1", "republic_add_5", "2"], LEGACY)
    assert L(t["dropped"]) == [None, "republic_add id coerced to null", None]
    assert L(t["result_id"]) == ["1", None, "2"]


def test_fixed_loader_keeps_republic_add_rows():
    t, _ = run(["1", "republic_add_5", "2"])
    assert t["dropped"].isna().all()
    assert L(t["result_id"]) == ["1", "republic_add_5", "2"]


def test_placeholders_and_nulls_dropped():
    t, _ = run(["-1", "3", "-20", None])
    assert L(t["dropped"]) == ["placeholder", None, "placeholder", "null id"]


def test_remap_applies_before_filter():
    t, _ = run(["5", "6"], remap={"5": "-1", "6": "60"})
    assert L(t["dropped"]) == ["placeholder", None]
    assert L(t["result_id"]) == [None, "60"]


# ------------------------------------------------------------ key numbering
def test_keys_are_app_rows_after_drops():
    # app rows: src 1 -> 0, src 3 -> 1 (src 0 placeholder, src 2 republic_add lost by the legacy loader)
    t, e = run(["-1", "10", "republic_add_1", "11"], corrections={"1": {"to_id": "99"}})
    assert L(t["app_row"]) == [None, 0, None, 1]
    assert t.loc[3, "result_id"] == "99"
    assert e.loc[0, "src_row"] == 3


def test_keys_keep_their_row_when_loader_keeps_added_rows():
    ids = ["10", "republic_add_1", "11"]
    legacy, _ = run(ids, LEGACY, corrections={"1": {"to_id": "99"}})
    fixed, _ = run(ids, corrections={"1": {"to_id": "99"}})
    assert legacy.loc[2, "result_id"] == fixed.loc[2, "result_id"] == "99"
    assert fixed.loc[1, "result_id"] == "republic_add_1"


def test_stale_key_is_reported_not_applied():
    t, e = run(["10", "11"], corrections={"5": {"to_id": "99"}})
    assert L(t["result_id"]) == ["10", "11"]
    assert not e.loc[0, "row_kept"]


# ------------------------------------------------------------ layer order
FILES = dict(staged_corrections={"0": 1, "1": 2, "2": 3},
             approved_corrections={"0": {"to_id": "50"}, "1": {"to_id": "50"}},
             corrections={"0": {"to_id": "70", "from_id": "10"}})


def test_app_order_active_wins():
    t, e = run(["10", "11", "12"], **FILES)
    assert L(t["result_id"]) == ["70", "50", "3"]
    assert L(t["decided_by"]) == ["corrections", "approved_corrections", "staged_corrections"]
    assert e[e.overwritten_by_later].shape[0] == 3   # staged 0, staged 1, approved 0


def test_approved_wins():
    t, _ = run(["10", "11", "12"], rb.Options(approved_wins=True), **FILES)
    assert L(t["result_id"]) == ["50", "50", "3"]


def test_from_id_check():
    # from_id is the source id although staged changed the row first: not a mismatch
    _, e = run(["10", "11"], staged_corrections={"0": "40"},
               corrections={"0": {"to_id": "70", "from_id": "10"}, "1": {"to_id": "70", "from_id": "99"}})
    act = e[e.layer == "corrections"].set_index("key")
    assert act.loc[0, "from_id_matches"] == True  # noqa: E712
    assert act.loc[1, "from_id_matches"] == False  # noqa: E712


def test_noop():
    _, e = run(["10"], corrections={"0": {"to_id": "10"}})
    assert bool(e.loc[0, "noop"])


# ------------------------------------------------------------ splits
def test_splits_only_with_flag():
    sp = {1: {"left_id": "L", "right_id": "R"}}
    t, _ = run(["10", "11"], splits=sp)
    assert L(t["result_id"]) == ["10", "11"] and t.loc[1, "split_left"] == "L"
    t, _ = run(["10", "11"], rb.Options(apply_splits=True), splits=sp)
    assert L(t["result_id"]) == ["10", "L"] and t.loc[1, "decided_by"] == "staged_splits"


# ------------------------------------------------------------ determinism
def test_digest_is_stable_and_order_free():
    t, _ = run(["1", "republic_add_5", "-1", "2"], corrections={"0": {"to_id": "9"}})
    assert rb.digest(t) == rb.digest(t.sample(frac=1, random_state=1))
    t2, _ = run(["1", "republic_add_5", "-1", "2"], corrections={"0": {"to_id": "8"}})
    assert rb.digest(t) != rb.digest(t2)


def test_entry_order_in_file_does_not_matter():
    a = {"2": {"to_id": "b"}, "0": {"to_id": "a"}}
    b = {"0": {"to_id": "a"}, "2": {"to_id": "b"}}
    ta, _ = run(["10", "11", "12"], corrections=a)
    tb, _ = run(["10", "11", "12"], corrections=b)
    assert rb.digest(ta) == rb.digest(tb)


# ------------------------------------------------------------ compare
def test_compare_flags_unrecorded():
    t, _ = run(["1", "2"], corrections={"0": {"to_id": "9"}})
    bake = src(["9", "5"])  # row 1 changed in the bake without any record
    c = rb.compare(t, bake, bake)
    assert c["unrecorded"].tolist() == [False, True]


# ------------------------------------------------------------ source-row keys
def test_source_row_keys_equal_app_row_keys():
    ids = ["-1", "10", "republic_add_1", "11", "12"]
    app = {"1": {"to_id": "90"}, "2": {"to_id": "91"}}          # app rows 1, 2 = src rows 3, 4
    src_keys = {"3": {"to_id": "90"}, "4": {"to_id": "91"}}
    a, _ = run(ids, corrections=app, splits={0: {"left_id": "L"}})
    b, _ = run(ids, rb.Options(key_numbering="source_row"), corrections=src_keys, splits={1: {"left_id": "L"}})
    assert rb.digest(a) == rb.digest(b)


def test_source_row_key_on_republic_add_row_applies_when_kept():
    t, _ = run(["10", "republic_add_1"], rb.Options(key_numbering="source_row"), corrections={"1": {"to_id": "77"}})
    assert L(t["result_id"]) == ["10", "77"]


def test_source_row_sources_in_app_row_files():
    ids = ["-1", "10", "11"]                       # app rows: 0 -> src 1, 1 -> src 2
    files = {"approved_corrections": {"1": {"to_id": "90", "source": "bulk_reassign_heinsius"}}}
    as_app, _ = run(ids, **files)                  # the app's reading: app row 1 = src 2
    assert L(as_app["result_id"]) == [None, "10", "90"]
    as_src, _ = run(ids, rb.Options(source_row_sources=rb.SOURCE_ROW_SOURCES), **files)   # src row 1
    assert L(as_src["result_id"]) == [None, "90", "11"]


def test_reviewer_entry_overwrites_exception_on_same_row():
    ids = ["-1", "10", "11"]
    files = {"approved_corrections": {"1": {"to_id": "90", "source": "bulk_reassign_heinsius"},
                                      "0": {"to_id": "70", "source": "approved_manual"}}}
    t, _ = run(ids, rb.Options(source_row_sources=rb.SOURCE_ROW_SOURCES), **files)
    assert L(t["result_id"]) == [None, "70", "11"]


# ------------------------------------------------------------ recording rc6's unrecorded ids
def _rec():
    import importlib.util as iu
    p = Path(__file__).resolve().parents[1] / "scripts" / "record_unrecorded_rc6_1705_1795.py"
    s = iu.spec_from_file_location("record_unrecorded", p)
    m = iu.module_from_spec(s)
    sys.modules["record_unrecorded"] = m
    s.loader.exec_module(m)
    return m


def test_add_entries_sorted_and_tagged():
    rec = _rec()
    rows = pd.DataFrame({"src_row": [12, 3], "src_id": ["1", "2"], "bake_id": ["9", "8"]})
    out = rec.add_entries({"5": {"to_id": "7"}}, rows, "20261222")
    assert list(out) == ["3", "5", "12"]
    assert out["3"] == {"to_id": "8", "from_id": "2", "approved_at": "2026-12-22T00:00:00",
                        "source": "rc6_bake_unrecorded"}


def test_add_entries_refuses_existing_key():
    rec = _rec()
    rows = pd.DataFrame({"src_row": [5], "src_id": ["1"], "bake_id": ["9"]})
    with pytest.raises(ValueError):
        rec.add_entries({"5": {"to_id": "7"}}, rows, "20261222")


def test_active_correction_to_placeholder_drops_row():
    # the app applies the active layer before build_merged's placeholder filter: the row leaves the bake;
    # a staged correction to -20 comes after the filter and stays
    t, _ = run(["10", "11"], staged_corrections={"1": "-20"},
               corrections={"0": {"to_id": "-20", "from_id": "10"}})
    assert L(t["result_id"]) == [None, "-20"]
    assert L(t["dropped"]) == ["placeholder by active correction", None]
