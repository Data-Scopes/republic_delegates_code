"""Splits in the release builder: the left man on the row, a copy for the right man, the split column."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
from build_release_1705_1795_rc6 import apply_splits  # noqa: E402


def frame() -> pd.DataFrame:
    return pd.DataFrame({"src_row": [10, 11, 12], "cons": ["100", "200", "300"], "date": ["1750-01-02"] * 3,
                         "class": ["delegate"] * 3, "offset": [5, 9, 14]})


def test_no_file_changes_nothing():
    r6, st = apply_splits(frame(), None)
    assert len(r6) == 3 and (r6["split_part"] == 0).all() and st["rows_split"] == 0


def test_left_and_right(tmp_path):
    p = tmp_path / "splits.json"
    p.write_text(json.dumps({"11": {"left_id": "201", "right_id": "400"}, "99": {"left_id": None, "right_id": "5"}}))
    r6, st = apply_splits(frame(), p)
    assert st["rows_split"] == 1 and st["right_rows_added"] == 1 and st["entries_without_row"] == 1
    assert st["left_changed"] == 1
    row = r6[(r6["src_row"] == 11) & (r6["split_part"] == 1)].iloc[0]
    assert row["cons"] == "201"
    dup = r6[r6["split_part"] == 2].iloc[0]
    assert dup["cons"] == "400" and dup["offset"] == 9 and dup["date"] == "1750-01-02"
    assert len(r6) == 4


def test_left_none_keeps_the_row(tmp_path):
    p = tmp_path / "splits.json"
    p.write_text(json.dumps({"10": {"left_id": None, "right_id": "500"}}))
    r6, st = apply_splits(frame(), p)
    assert r6.loc[r6["split_part"] == 1, "cons"].iloc[0] == "100" and st["left_changed"] == 0
    assert set(r6.loc[r6["src_row"] == 10, "cons"]) == {"100", "500"}
