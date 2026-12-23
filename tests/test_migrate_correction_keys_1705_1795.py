"""Tests for scripts/migrate_correction_keys_1705_1795.py on a small worksheet fixture.

uv run --with pytest --with pandas --with pyarrow --with tabulate pytest tests/test_migrate_correction_keys_1705_1795.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

_p = Path(__file__).resolve().parents[1] / "scripts" / "migrate_correction_keys_1705_1795.py"
_spec = importlib.util.spec_from_file_location("migrate_keys", _p)
mk = importlib.util.module_from_spec(_spec)
sys.modules["migrate_keys"] = mk
_spec.loader.exec_module(mk)
rb = mk.rb

IDS = ["-20", "10", "republic_add_1", "11", "-1", "12"]   # app rows: 0->1, 1->3, 2->5


@pytest.fixture
def ws(tmp_path):
    pd.DataFrame({"j": 1750, "m": 1, "d": 1, "offset": range(6), "end": range(1, 7),
                  "lowerpattern": [f"f{i}" for i in range(6)], "delegate_id": IDS}).to_parquet(tmp_path / mk.SOURCE)
    files = {"staged_corrections": {"0": 40, "2": "42"},
             "approved_corrections": {"1": {"to_id": "51", "source": "approved_manual"}},
             "corrections": {"2": {"to_id": "72", "from_id": "12", "source": "manual"}},
             "staged_splits": {"1": {"left_id": "L", "right_id": "R"}}}
    for n, d in files.items():
        (tmp_path / f"{n}.json").write_text(json.dumps(d))
    (tmp_path / "remappings.json").write_text("[]")
    return tmp_path


def test_app_rows():
    src = pd.DataFrame({"delegate_id": IDS})
    assert mk.app_rows(src, {}) == [1, 3, 5]


def test_migrate_keys_maps_and_sorts():
    assert mk.migrate_keys({"2": "b", "0": "a"}, [1, 3, 5]) == {"1": "a", "5": "b"}
    assert list(mk.migrate_keys({"2": "b", "0": "a"}, [1, 3, 5])) == ["1", "5"]


def test_migrate_keys_rejects_out_of_range():
    with pytest.raises(ValueError):
        mk.migrate_keys({"3": "x"}, [1, 3, 5])


def test_dry_run_writes_nothing(ws):
    before = {p.name: p.read_bytes() for p in ws.iterdir()}
    assert mk.main(["--ws", str(ws)]) == 0
    assert {p.name: p.read_bytes() for p in ws.iterdir()} == before


def test_write_migrates_backs_up_and_marks(ws):
    orig = (ws / "corrections.json").read_text()
    assert mk.main(["--ws", str(ws), "--write", "--date", "20990101"]) == 0
    assert json.loads((ws / "corrections.json").read_text()) == {"5": {"to_id": "72", "from_id": "12",
                                                                        "source": "manual"}}
    assert json.loads((ws / "staged_corrections.json").read_text()) == {"1": 40, "5": "42"}
    assert json.loads((ws / "staged_splits.json").read_text()) == {"3": {"left_id": "L", "right_id": "R"}}
    assert (ws / "corrections.bak_app_row_20990101.json").read_text() == orig
    marker = json.loads((ws / rb.KEYS_MARKER).read_text())
    assert marker["numbering"] == "source_row"
    assert all(p["equal"] for m, p in marker["proof"].items() if m != "exceptions")


def test_refuses_second_migration(ws):
    mk.main(["--ws", str(ws), "--write", "--date", "20990101"])
    with pytest.raises(SystemExit):
        mk.main(["--ws", str(ws), "--write", "--date", "20990102"])


def test_output_is_byte_deterministic(ws, tmp_path_factory):
    other = tmp_path_factory.mktemp("ws2")
    for p in ws.iterdir():
        (other / p.name).write_bytes(p.read_bytes())
    mk.main(["--ws", str(ws), "--write", "--date", "20990101"])
    mk.main(["--ws", str(other), "--write", "--date", "20990101"])
    for n in mk.FILES:
        assert (ws / f"{n}.json").read_bytes() == (other / f"{n}.json").read_bytes()


def test_rebuild_reads_marker_and_gives_same_trace(ws):
    def trace():
        src = pd.read_parquet(ws / mk.SOURCE)
        raws = {n: json.loads((ws / f"{n}.json").read_text()) for n in mk.FILES}
        marker = ws / rb.KEYS_MARKER
        num = json.loads(marker.read_text())["numbering"] if marker.exists() else "app_row"
        return mk.trace_digest(src, raws, {}, num, legacy=False)
    before = trace()
    mk.main(["--ws", str(ws), "--write", "--date", "20990101"])
    assert trace() == before


def test_source_row_sources_keep_their_key():
    raw = {"0": {"to_id": "a", "source": "bulk_reassign_heinsius"}, "1": {"to_id": "b"}}
    assert mk.migrate_keys(raw, [1, 3, 5], 6) == {"0": raw["0"], "3": raw["1"]}


def test_reviewer_entry_wins_collision_and_exception_is_logged():
    raw = {"1": {"to_id": "a", "source": "bulk_reassign_heinsius"},   # source row 1
           "0": {"to_id": "b", "source": "approved_manual"}}          # app row 0 = source row 1
    dropped = []
    assert mk.migrate_keys(raw, [1, 3, 5], 6, dropped) == {"1": raw["0"]}
    assert dropped == [(1, raw["1"])]


def test_ordinary_collision_raises():
    with pytest.raises(ValueError):
        mk.migrate_keys({"0": "a", "1": "b"}, [1, 1, 5], 6)


def test_proof_holds_with_a_collision(ws):
    # a Heinsius-style entry keyed by source row 3, and a reviewer's entry on the same row (app row 1)
    (ws / "approved_corrections.json").write_text(json.dumps({
        "3": {"to_id": "14024", "source": "bulk_reassign_heinsius"},
        "1": {"to_id": "16887", "source": "approved_manual"}}))
    assert mk.main(["--ws", str(ws), "--write", "--date", "20990101"]) == 0
    marker = json.loads((ws / rb.KEYS_MARKER).read_text())
    assert all(p["equal"] for m, p in marker["proof"].items() if m != "exceptions")
    assert marker["proof"]["exceptions"]["dropped_for_a_reviewer_entry_on_the_same_row"]["approved_corrections"] == 1
    assert json.loads((ws / "approved_corrections.json").read_text()) == {
        "3": {"to_id": "16887", "source": "approved_manual"}}
