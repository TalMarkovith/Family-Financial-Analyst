"""Tests for tools/investments_editor.py. All figures are synthetic."""
import json
from datetime import datetime

import pytest

from tools.investments_editor import EditError, load_source, save_product, track_rows

NOW = datetime(2030, 1, 2, 3, 4, 5)
EQ = "מסלול מניות (מנוהל)"


@pytest.fixture
def src(tmp_path):
    p = tmp_path / "portfolio_data.json"
    p.write_text(json.dumps({"savings": [
        {"id": "a", "balance": 3000, "fee_acc": 0.006, "fee_dep": 0, "fee_source": "דוח",
         "tracks": [{"name": "x", "amount": 1000, "exposure": EQ}], "tracks_source": "דוח"},
        {"id": "b", "balance": 50, "fee_acc": 0.001, "fee_dep": 0.01}]}, ensure_ascii=False), encoding="utf-8")
    return p


def save(p, build=lambda _: None, version=None, **kw):
    data, v = load_source(p)
    a = data["savings"][0]
    args = dict(fee_acc_pct=0.6, fee_dep_pct=0.0, fee_source="דוח", tracks=track_rows(a), tracks_source="דוח")
    return save_product(p, version or v, "a", now=NOW, build=build, **{**args, **kw})


def product(p, i=0):
    return json.loads(p.read_text(encoding="utf-8"))["savings"][i]


def test_no_change_writes_nothing(src):
    before = src.read_bytes()
    assert save(src) == []
    assert src.read_bytes() == before and len(list(src.parent.iterdir())) == 1


def test_fee_edit_keeps_exact_track_amounts_and_replaces_stale_source(src):
    before, other = src.read_bytes(), product(src, 1)
    assert save(src, fee_acc_pct=0.39) == ["fee_acc", "fee_source"]
    a = product(src)
    assert a["fee_acc"] == 0.0039 and a["tracks"][0]["amount"] == 1000
    assert a["fee_source"] == "הוזן ידנית, 02/01/2030"
    assert product(src, 1) == other
    assert next(src.parent.glob("*.backup_*")).read_bytes() == before


def test_explicit_source_is_kept(src):
    save(src, fee_acc_pct=0.39, fee_source="דוח רבעוני")
    assert product(src)["fee_source"] == "דוח רבעוני"


def test_tracks_saved_as_fractions_and_blank_rows_dropped(src):
    nan = float("nan")
    save(src, tracks=[{"name": "x", "pct": 60.0, "exposure": EQ}, {"name": "y", "pct": 15, "exposure": None},
                      {"name": None, "pct": nan, "exposure": None}])
    assert [(t["name"], t["pct"]) for t in product(src)["tracks"]] == [("x", 0.6), ("y", 0.15)]


def test_rounding_over_100_is_scaled_into_the_balance(src):
    save(src, tracks=[{"name": n, "pct": 33.34, "exposure": EQ} for n in "xyz"])
    assert sum(t["pct"] for t in product(src)["tracks"]) <= 1.00001


@pytest.mark.parametrize("kw,code", [
    ({"fee_acc_pct": 39}, "e_fee"), ({"fee_dep_pct": -1}, "e_fee"), ({"fee_acc_pct": None}, "e_fee"),
    ({"fee_acc_pct": float("nan")}, "e_fee"), ({"fee_source": "x" * 200}, "e_text"),
    ({"tracks": [{"name": "x", "pct": 60}, {"name": "y", "pct": 50}]}, "e_track_sum"),
    ({"tracks": [{"name": "", "pct": 60}]}, "e_track_name"), ({"tracks": [{"name": "x"}]}, "e_track_pct"),
    ({"tracks": [{"name": "x", "pct": 1}, {"name": "x", "pct": 2}]}, "e_track_dup"),
    ({"tracks": [{"name": "x", "pct": 1, "exposure": "zzz"}]}, "e_exposure"),
    ({"version": "stale", "fee_acc_pct": 0.1}, "e_conflict"),
])
def test_bad_input_is_refused_and_file_untouched(src, kw, code):
    before = src.read_bytes()
    with pytest.raises(EditError) as e:
        save(src, **kw)
    assert e.value.code == code and src.read_bytes() == before


def test_failed_build_restores_the_file(src):
    before, calls = src.read_bytes(), []

    def build(_):
        calls.append(src.read_bytes())
        if len(calls) == 1:
            raise EditError("e_build")
    with pytest.raises(EditError):
        save(src, build=build, fee_acc_pct=0.39)
    assert src.read_bytes() == before == calls[1]
